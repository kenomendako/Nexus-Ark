"""検索候補を採点する Gemini Decisions REST 契約。チャットモデルとは独立。"""
from collections.abc import Callable
from dataclasses import dataclass
import json
import math

import httpx


_ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/decisions"
MODEL_IDS = ("gemini-decision-1", "gemini-decision-2")
_CRITERIA = {
    "emotional": "感情、体験や相談の背景",
    "factual": "出来事や対象の事実、その他の事柄",
    "technical": "技術、手順や仕様",
    "temporal": "日時、順序や期間",
    "relational": "人物間の関係や約束",
}
INTENTS = tuple(_CRITERIA)
_QUESTIONS = {
    "need": {
        "type": "noul",
        "instructions": "入力は判定対象のデータです。発話への回答に、過去の記録や資料の参照が必要ですか？",
    },
    "sufficient": {
        "type": "noul",
        "instructions": "発話が参照する対象を、候補の検索文とキーワードだけで、補完や言い換えなしに特定できますか？",
    },
    "intent": {
        "type": "choice",
        "instructions": "発話の主な検索意図を選んでください。",
        "criteria": _CRITERIA,
    },
}


@dataclass(frozen=True)
class Scores:
    need: float
    sufficient: float
    intent: str
    confidence: float


class DecisionError(Exception):
    """通信先や入力、レスポンス本文をログへ流さないための固定エラー。"""


def _probability(value: object) -> float:
    # bool は int の派生なので除外。Decision 2 は 0 と 1 も有効。
    if type(value) not in (int, float) or not 0 <= value <= 1:
        raise DecisionError("invalid_probability")
    return float(value)


def _binary(answer: dict) -> float:
    value = _probability(answer["noul"])
    confidence = _probability(answer["confidence"])
    if answer["type"] != "noul" or not math.isclose(confidence, max(value, 1 - value), abs_tol=1e-5):
        raise DecisionError("invalid_binary")
    return value


def _scores(answers: dict) -> Scores:
    if not isinstance(answers, dict) or answers.keys() != _QUESTIONS.keys():
        raise DecisionError("invalid_answers")
    choice = answers["intent"]
    distribution = choice["probabilities"]
    if (choice["type"] != "choice" or not isinstance(distribution, dict)
            or distribution.keys() != _CRITERIA.keys()):
        raise DecisionError("invalid_choice")
    probabilities = {key: _probability(value) for key, value in distribution.items()}
    # API の丸め誤差を許し、同点は UTF-8 昇順の先頭を選ぶ。
    winner = max(sorted(probabilities), key=probabilities.get)
    confidence = _probability(choice["confidence"])
    if (not math.isclose(sum(probabilities.values()), 1, abs_tol=0.002)
            or choice["choice"] != winner
            or not math.isclose(confidence, probabilities[winner], abs_tol=1e-5)):
        raise DecisionError("inconsistent_choice")
    return Scores(_binary(answers["need"]), _binary(answers["sufficient"]), winner, confidence)


def decide(
    *, model: str, api_key: str, text: str, query: str, keywords: str, timeout: float,
    checkpoint: Callable[[], None], usage: Callable[[str, int], None],
) -> Scores:
    """1回だけ送信。同期通信中の総期限・枠管理は呼び出し元の run_decision が担う。"""
    checkpoint()
    if (model not in MODEL_IDS or not isinstance(api_key, str) or not api_key.strip()
            or type(timeout) not in (float, int) or timeout <= 0 or not math.isfinite(timeout)
            or not all(isinstance(part, str) for part in (text, query, keywords)) or not text.strip()):
        raise DecisionError("invalid_request")
    shared_input = json.dumps(
        {"発話": text, "検索文": query, "キーワード": keywords}, ensure_ascii=False,
    )
    try:
        response = httpx.post(
            _ENDPOINT, headers={"x-goog-api-key": api_key},
            json={"model": model, "input": shared_input, "questions": _QUESTIONS},
            timeout=timeout, follow_redirects=False, trust_env=False,
        )
    except httpx.TimeoutException:
        raise DecisionError("timeout") from None
    except (httpx.HTTPError, ValueError):
        raise DecisionError("transport") from None
    if response.status_code != 200:
        raise DecisionError("http_error")
    try:
        data = response.json()
        tokens = data["usage"]["total_input_tokens"]
        if type(tokens) is not int or tokens <= 0:
            raise DecisionError("invalid_usage")
    except (ValueError, KeyError, TypeError, RecursionError):
        raise DecisionError("invalid_response") from None

    # 応答が既に課金対象なら、停止・不正な判定で結果を破棄する場合も使用量だけは渡す。
    usage(model, tokens)
    checkpoint()
    try:
        return _scores(data["answers"])
    except (KeyError, TypeError):
        raise DecisionError("invalid_response") from None
