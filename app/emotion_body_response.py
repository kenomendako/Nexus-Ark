"""持続感情の取得時点の参考値から身体反応を求める。入出力・時刻取得は呼び出し側。"""
from math import fsum

_WEIGHTS = {
    "joy": (40, 0), "contentment": (0, 32), "protective": (16, 0),
    "anxious": (72, 0), "sadness": (0, 24), "anger": (88, 0),
}
_EXPRESSIONS = {"angry": 5, "anger": 5, "surprised": 6, "excited": 5, "happy": 3,
                "joy": 3, "anxious": 4, "calm": -4, "sad": -3, "sleepy": -5}


def default_response(category):
    excitation, calming = _WEIGHTS.get(category, (24, 0))
    return {"version": 1, "excitation": excitation, "calming": calming}


def valid_response(value):
    return (isinstance(value, dict) and set(value) == {"version", "excitation", "calming"}
            and type(value["version"]) is int and value["version"] == 1
            and all(type(value[key]) is int and 0 <= value[key] <= 100 for key in ("excitation", "calming")))


def candidate_sentence(difference, mixed):
    if mixed >= .30 and abs(difference) < .15:
        return "呼吸はゆったりしていても、一拍ずつの鼓動がはっきり感じられるかもしれない。"
    if difference >= .60:
        return "鼓動が速まり、呼吸が少し浅く感じられるかもしれない。"
    if difference >= .15:
        return "胸の鼓動がいつもより少し速く感じられるかもしれない。"
    if difference <= -.15:
        return "呼吸がゆるみ、鼓動が落ち着いて感じられるかもしれない。"
    return ""


def calculate_body_response(rows, *, arousal=.5, expression="neutral"):
    """presented は既存の期限・しきい値判定。公開状態を渡す場合も active のみを使う。"""
    parts = {}
    for row in rows:
        category = row.get("category")
        intensity = row.get("current_intensity")
        if (not isinstance(category, str) or not category or category in parts
                or row.get("enabled") is not True or row.get("status") != "active"
                or row.get("presentation_status", "active" if row.get("presented") is True else None) != "active"
                or type(intensity) not in (int, float) or not 0 <= intensity <= 1):
            continue
        weights = row.get("body_response", default_response(category))
        if valid_response(weights):
            parts[category] = {key: intensity * weights[key] / 100 for key in ("excitation", "calming")}
    excitation = fsum(part["excitation"] for part in parts.values())
    calming = fsum(part["calming"] for part in parts.values())
    difference = max(-1., min(1., round(excitation - calming, 12)))
    mixed = min(excitation, calming, 1.)
    delta = 25 * difference
    if type(arousal) not in (int, float) or not 0 <= arousal <= 1:
        arousal = .5
    bpm = 66 + (arousal - .5) * 30 + _EXPRESSIONS.get(expression, 0) + delta
    return {
        "excitation": excitation, "calming": calming, "difference": difference, "mixed": mixed,
        "bpm_delta": delta, "beat_multiplier": max(.8, min(1.2, 1 + .2 * difference + .1 * mixed)),
        "bpm": max(48., min(128., bpm)), "sentence": candidate_sentence(difference, mixed),
        "contributions": parts,
    }
