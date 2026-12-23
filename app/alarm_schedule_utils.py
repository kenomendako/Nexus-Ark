"""アラーム予定の重複・発火判定と通知結果の整形。"""
import datetime
from typing import Any, Dict


def find_duplicate_alarm(alarm_data: dict, existing_alarms, *, datetime_type=datetime.datetime) -> Dict[str, Any] | None:
    """
    同一ルーム、同一時刻において、実質的にスケジュールが重なるアラームが既に存在するかチェックする。
    例：毎週月曜のアラームがあるときに、単発で「明日の月曜」を設定しようとした場合も重複とみなす。
    """

    target_time = alarm_data.get("time")
    target_character = alarm_data.get("character")
    target_date = alarm_data.get("date")
    target_days = set(alarm_data.get("days", []))

    # ターゲットが単発日付の場合、その曜日を算出
    target_date_day = None
    if target_date:
        try:
            target_date_day = datetime_type.strptime(target_date, "%Y-%m-%d").strftime("%a").lower()
        except:
            pass

    for alarm in existing_alarms:
        if (alarm.get("time") == target_time and
            alarm.get("character") == target_character):

            existing_date = alarm.get("date")
            existing_days = set(alarm.get("days", []))

            # 1. 両方単発日付の場合 -> 日付が一致すれば重複
            if target_date and existing_date:
                if target_date == existing_date:
                    return alarm
                continue

            # 2. 両方繰り返し（曜日）の場合 -> 曜日に重なりがあれば重複
            if not target_date and not existing_date:
                if target_days.intersection(existing_days):
                    return alarm
                continue

            # 3. 混合（一方が単発、他方が繰り返し）の場合
            if target_date: # 新規が単発、既存が繰り返し
                if target_date_day in existing_days:
                    return alarm
            else: # 新規が繰り返し、既存が単発
                try:
                    existing_date_day = datetime_type.strptime(existing_date, "%Y-%m-%d").strftime("%a").lower()
                    if existing_date_day in target_days:
                        return alarm
                except:
                    pass

    return None


def _notification_result(service, success, message, status_code=None, request_id=None, errors=None):
    return {
        "service": service,
        "success": bool(success),
        "message": message,
        "status_code": status_code,
        "request_id": request_id,
        "errors": errors or [],
    }


def _format_notification_failure(result):
    if not isinstance(result, dict):
        return "通知送信結果を確認できませんでした。"

    details = []
    if result.get("message"):
        details.append(str(result["message"]))
    if result.get("status_code") is not None:
        details.append(f"HTTP {result['status_code']}")
    if result.get("request_id"):
        details.append(f"request={result['request_id']}")
    errors = result.get("errors") or []
    if errors:
        details.append(" / ".join(str(error) for error in errors))
    return " / ".join(details) if details else "通知送信に失敗しました。"


def should_trigger_autonomous_action(
    elapsed_minutes: float,
    inactivity_limit: float,
    should_contact: bool,
) -> bool:
    """最低無操作時間と動機判定の両方を満たす場合だけ通常自律行動を許可する。"""
    return elapsed_minutes >= inactivity_limit and should_contact


def is_alarm_due(alarm, now_dt, now_t, current_day_short, *, datetime_type=datetime.datetime) -> bool:
    """1回の時刻チェックで取得済みの分・曜日を全予定に共用する。"""
    if not alarm.get("enabled", True) or alarm.get("time") != now_t:
        return False
    if alarm.get("date"):
        try:
            return datetime_type.strptime(alarm["date"], "%Y-%m-%d").date() == now_dt.date()
        except (ValueError, TypeError):
            return False
    days = [day.lower() for day in alarm.get("days", [])]
    return not days or current_day_short in days
