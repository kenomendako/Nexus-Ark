"""取得済みの動機・感情データに対する評価と整形。"""

import json
import math
import re
from typing import Dict, List


def _is_unresolved_question(question: Dict) -> bool:
    """保持期間中の解決済み問いを、現在の関心として再利用しない。"""
    if not isinstance(question, dict):
        return False
    if question.get("resolved_at"):
        return False
    return str(question.get("resolution_state") or "").strip().lower() != "resolved"


def _relationship_level(intentions) -> float:
    """未解消の意図だけから注意の強さを出す。感情の推定値は加えない。"""
    if not isinstance(intentions, list):
        return 0.0
    values = []
    for item in intentions:
        if not isinstance(item, dict) or item.get("status") != "active":
            continue
        value = item.get("salience", 0.0)
        if isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value):
            values.append(max(0.0, min(1.0, float(value))))
    return min(1.0, max(values) + min(0.15, 0.05 * (len(values) - 1))) if values else 0.0


def apply_satisfaction_decay(drives, satisfaction, now, parse_time):
    adjusted = dict(drives)
    for drive_name, value in drives.items():
        data = satisfaction.get(drive_name, {}) if isinstance(satisfaction, dict) else {}
        level = float(data.get("level", 0.0) or 0.0)
        applied_at = data.get("applied_at")
        if level <= 0 or not applied_at:
            continue
        try:
            applied = parse_time(str(applied_at))
        except Exception:
            continue
        hours = max(0.0, (now - applied).total_seconds() / 3600)
        effective = level * math.exp(-hours / 12.0)
        adjusted[drive_name] = max(0.0, value - effective)
    return adjusted


def apply_recency_bias_correction(drives, recent):
    adjusted = dict(drives)

    if not recent:
        return adjusted

    last_drive = recent[0] if recent else None
    consecutive_count = 0
    for d in recent:
        if d == last_drive:
            consecutive_count += 1
        else:
            break

    # 2回連続: -0.10、3回以上: -0.15
    if consecutive_count >= 2 and last_drive in adjusted:
        penalty = min(0.15, consecutive_count * 0.05)
        adjusted[last_drive] = max(0.0, adjusted[last_drive] - penalty)

    return adjusted


def purpose_goal_alignment_bonus(goal, profile):
    goal_text = str(goal.get("goal", "")).casefold()
    if not goal_text:
        return 0.0
    terms = []
    for item in profile.get("active_interests", []):
        if isinstance(item, dict):
            terms.append(str(item.get("topic", "")))
        else:
            terms.append(str(item))
    for item in profile.get("stable_interests", []):
        terms.append(str(item))
    for term in terms:
        text = term.strip().casefold()
        if len(text) >= 2 and (text in goal_text or goal_text in text):
            return 0.1
    return 0.0


def research_thread_stagnation_bonus(threads, today, parse_time):
    bonus = 0.0
    for thread in threads:
        last_deepened = thread.get("last_deepened_at") or thread.get("updated_at", "")
        if not last_deepened:
            continue
        try:
            last_dt = parse_time(last_deepened[:19], "%Y-%m-%d %H:%M:%S")
            days_stale = (today - last_dt).days
            if days_stale >= 3:
                # 3日: +0.05, 7日: +0.10, 14日+: +0.10（キャップ）
                bonus += min(0.10, days_stale * 0.015)
        except Exception:
            continue
    return min(0.3, bonus)


def goal_stagnation_penalty(active_goals, today, parse_time):
    stagnant_count = 0
    for goal in active_goals:
        progress_notes = goal.get("progress_notes", [])
        if progress_notes:
            # 最新の進捗ノートからタイムスタンプを抽出
            last_note = progress_notes[-1] if progress_notes else ""
            match = re.search(r"\d{4}-\d{2}-\d{2}", str(last_note))
            if match:
                try:
                    last_progress = parse_time(match.group(), "%Y-%m-%d")
                    if (today - last_progress).days >= 7:
                        stagnant_count += 1
                    continue
                except Exception:
                    pass
        # 進捗ノートがない場合、作成日からの経過日数で判定
        created_str = goal.get("created_at", "")
        if created_str:
            try:
                created = parse_time(created_str[:10], "%Y-%m-%d")
                if (today - created).days >= 7:
                    stagnant_count += 1
            except Exception:
                pass

    if len(active_goals) == 0:
        return 0.0
    stagnant_ratio = stagnant_count / len(active_goals)
    # 半分以上停滞: -0.1、全部停滞: -0.15
    if stagnant_ratio >= 0.5:
        return min(0.15, stagnant_ratio * 0.15)
    return 0.0


def format_emotion_prompt(entries, names, body):
    entries = sorted(entries, key=lambda item: (-item["current_intensity"], item["category"]))
    lines = []
    if names:
        # 引用符で名前の境界を保ち、名前内の区切り記号も一つの項目として示す。
        lines.append("\n利用できる独自感情項目（名前のみ）：" + json.dumps(names, ensure_ascii=False))
        lines.append("残しておきたい余韻や変化は、必要なら持続感情として記録できます。申告は任意で、未申告から気持ちの有無は判断しません。")
    if entries:
        lines.append("\n### 前回申告した感情の余韻")
        for entry in entries[:2]:
            lines.append(f"- {entry['name']}: 申告時{entry['intensity']:.2f}、"
                         f"{entry['elapsed_hours']:.1f}時間経過、時間減衰の参考値{entry['current_intensity']:.2f}。")
        lines.append("今の感情はあなた自身で見直せます。")
    return ("\n".join(lines) + "\n" if lines else ""), body


def parse_question_resolution_response(response):
    """問い解決判定のLLM応答を構造化する。旧形式の番号列にも対応。"""
    if not response:
        return []
    text = response.strip()
    if text.upper() == "NONE":
        return []
    try:
        json_match = re.search(r"```json\s*([\s\S]*?)\s*```", text, re.IGNORECASE)
        content = json_match.group(1).strip() if json_match else text
        data = json.loads(content)
        if isinstance(data, dict):
            data = data.get("results", [])
        if isinstance(data, list):
            normalized = []
            for item in data:
                if not isinstance(item, dict):
                    continue
                try:
                    idx = int(item.get("index"))
                except (TypeError, ValueError):
                    continue
                state = str(item.get("state", "not_resolved")).strip().lower()
                if state not in ("resolved", "partial", "contradicted", "not_resolved"):
                    state = "not_resolved"
                if state == "not_resolved":
                    continue
                item["index"] = idx
                item["state"] = state
                normalized.append(item)
            return normalized
    except Exception:
        pass

    # 旧形式: "1,3"
    # 根拠なしで解決済みにすると学びが失われるため、部分進捗扱いに留める。
    results = []
    for part in text.replace(" ", "").split(","):
        try:
            results.append({
                "index": int(part),
                "state": "partial",
                "progress_summary": "解決候補として検出されたが、回答要約と根拠が不足しているため保留",
                "evidence": "LLMが旧形式の番号のみを返した"
            })
        except ValueError:
            continue
    return results
