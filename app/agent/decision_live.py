"""合成比較の実送信専用。会話設定・台帳・ルームは参照しない。"""
import os
import re
from time import monotonic

import httpx

from agent import decision_client
from agent.decision_runtime import JUDGE_SECONDS
from agent.retrieval_budget import DECISION_SECONDS, run_decision
from agent.retrieval_planner import prompts


def callbacks(model, api_key):
    if model not in decision_client.MODEL_IDS or not api_key.strip():
        raise ValueError("invalid benchmark settings")
    processing = os.getenv("NEXUS_DECISION_BENCH_PROCESSING_MODEL", "gemini-2.5-flash-lite")
    if not re.fullmatch(r"gemini-[a-z0-9.-]+", processing) or processing.startswith("gemini-decision"):
        raise ValueError("invalid processing model")
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{processing}:generateContent"
    started = None

    def judge(text, query, keywords):
        nonlocal started
        started = monotonic()

        def invoke(check):
            return decision_client.decide(
                model=model, api_key=api_key, text=text, query=query, keywords=keywords,
                timeout=JUDGE_SECONDS, checkpoint=check, usage=lambda *_: None,
            )

        return run_decision(invoke, lambda: None, JUDGE_SECONDS)

    def enrich(text):
        # current は専用の callbacks を使い、active だけ判定と補完で期限を共有する。
        remaining = DECISION_SECONDS if started is None else DECISION_SECONDS - (monotonic() - started)
        if remaining <= 0:
            raise TimeoutError
        system, question = prompts(text)

        def invoke(check):
            check()
            response = httpx.post(
                url, headers={"x-goog-api-key": api_key},
                json={"systemInstruction": {"parts": [{"text": system}]},
                      "contents": [{"role": "user", "parts": [{"text": question}]}]},
                timeout=remaining, follow_redirects=False, trust_env=False,
            )
            check()
            if response.status_code != 200:
                raise decision_client.DecisionError("enrichment_failed")
            parts = response.json()["candidates"][0]["content"]["parts"]
            return "".join(part.get("text", "") for part in parts if not part.get("thought"))

        return run_decision(invoke, lambda: None, remaining)

    return judge, enrich
