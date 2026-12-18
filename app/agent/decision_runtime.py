"""チャットからの Decisions 呼び出し。既定無効、Developer API 専用。"""
from dataclasses import dataclass, field
import os
from time import monotonic

from agent import decision_client
from agent.retrieval_budget import DECISION_SECONDS, run_decision
from api.lite_runtime_controls import (
    mark_lite_external_request_started, mark_lite_external_request_finished,
)
import chat_latency


JUDGE_SECONDS = 1.0


def plain_submission(parts, messages):
    """履歴結合・添付・情景などで増えたテキストを判定入力へ渡さない。"""
    if not parts or len(parts) != 1 or not messages:
        return False
    text = parts[0]
    if isinstance(text, dict) and text.get("type") == "text":
        text = text.get("text")
    return isinstance(text, str) and bool(text.strip()) and messages[-1].content == text


def _record_usage(model, tokens):
    # 部屋のキーや料金プランを専用キーのものとして計上しない。
    import usage_ledger
    usage_ledger.record_turn({
        "provider": "google", "model_name": model, "input_tokens": tokens, "output_tokens": 0,
    }, source="retrieval_decision")


def configured(state):
    connection = state.get("_gemini_connection")
    if (state.get("_decision_eligible") is not True or state.get("autonomous_action")
            or not isinstance(connection, dict) or connection.get("backend") != "developer"):
        return None
    import config_manager
    import gemini_connection
    try:
        # 明示的な無効化・片側だけの設定も尊重し、別のキーで補完しない。
        if "NEXUS_DECISION_MODE" in os.environ or "NEXUS_DECISION_API_KEY" in os.environ:
            mode = os.getenv("NEXUS_DECISION_MODE", "")
            model = os.getenv("NEXUS_DECISION_MODEL", "gemini-decision-2")
            key = os.getenv("NEXUS_DECISION_API_KEY", "").strip()
        else:
            mode = "active"
            model = config_manager.get_decision_model()
            if not model:
                return None
            key = config_manager.get_registered_decision_key()
        if mode not in ("active", "shadow") or model not in decision_client.MODEL_IDS or not key:
            return None
        provider, processing, _ = config_manager.get_effective_internal_model("processing")
        if (provider != "google" or not processing
                or gemini_connection.get_connection(force_global=True).get("backend") != "developer"):
            return None
    except Exception:
        return None
    return Runtime(mode, model, key)


@dataclass
class Runtime:
    mode: str
    model: str
    key: str = field(repr=False)
    start: float | None = None
    elapsed: float = 0.0

    def judge(self, text, query, keywords, checkpoint):
        def invoke(check):
            check()
            mark_lite_external_request_started()
            try:
                return decision_client.decide(
                    model=self.model, api_key=self.key, text=text, query=query, keywords=keywords,
                    timeout=JUDGE_SECONDS, checkpoint=check, usage=_record_usage,
                )
            finally:
                mark_lite_external_request_finished()

        self.start = monotonic()
        try:
            return run_decision(invoke, checkpoint, JUDGE_SECONDS)
        finally:
            self.elapsed = monotonic() - self.start

    def remaining(self):
        if self.start is None or self.mode == "shadow":
            return DECISION_SECONDS
        return max(0.0, DECISION_SECONDS - (monotonic() - self.start))

    def observe(self, route, scores, current):
        chat_latency.record_decision(self.model, self.mode, self.elapsed, route, scores, current)
