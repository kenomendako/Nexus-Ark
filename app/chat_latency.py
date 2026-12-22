"""チャットの任意計測。本文・例外・識別子をイベントに渡さない。"""
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar, copy_context
from functools import wraps
import json
import os
from time import monotonic
from uuid import uuid4


_OUTPUT = os.getenv("NEXUS_CHAT_LATENCY_JSONL")
_trace = ContextVar("chat_latency", default=None)
_active = ContextVar("chat_stage", default=None)
_vectors = ContextVar("retrieval_vectors", default=None)
_STAGES = frozenset("""
turn agent history history_summary scenery context retrieval decision index_load embedding_setup embedding embedding_hit intent similarity
memory knowledge keyword entity first_chunk last_chunk invoke tool questions emotion
save_user save_reply state lock_wait
monthly_log planning context_files prepare_pair search_pair log_cache_hit log_parse
""".split())
_MODELS = frozenset("google openai local anthropic other unknown processing summarization".split())


def model_kind(llm):
    """実インスタンスの種類だけを残す。ユーザー指定の名前は記録しない。"""
    name = type(llm).__name__.lower()
    for key, kind in (("gemini", "google"), ("google", "google"), ("openai", "openai"),
                      ("anthropic", "anthropic"), ("claude", "anthropic"),
                      ("llama", "local"), ("ollama", "local")):
        if key in name:
            return kind
    return "other"


@contextmanager
def embedding_scope():
    token = _vectors.set({})
    try:
        yield
    finally:
        _vectors.get().clear()
        _vectors.reset(token)


def embedding_cache():
    return _vectors.get()


def bind_worker(operation):
    """グラフ実行スレッドへ計測だけを明示的に渡す。"""
    trace = _trace.get()
    if trace is None:
        return operation

    def run():
        token = _trace.set(trace)
        try:
            return operation()
        finally:
            _trace.reset(token)
    return run


def _record(stage, start, end, ok, model=None):
    trace = _trace.get()
    if trace is None or stage not in _STAGES:
        return
    event = {"stage": stage, "ms": round((end - start) * 1000, 3), "ok": ok}
    if model is not None:
        event["model"] = model if model in _MODELS else "unknown"
    trace.append(event)


@contextmanager
def _measure(stage, model):
    current = {"stage": stage, "model": model, "ok": False}
    token = _active.set(current)
    start = monotonic()
    try:
        yield
        current["ok"] = True
    finally:
        _active.reset(token)
        _record(stage, start, monotonic(), current["ok"], current["model"])


def note_model(llm):
    """内部処理も実際に生成できたクライアントの種類で集計する。"""
    current = _active.get()
    if current is not None and current["stage"] in {"decision", "questions", "scenery", "history_summary"}:
        current["model"] = model_kind(llm)


def span(stage, model=None):
    if _trace.get() is None:
        return nullcontext()
    return _measure(stage, model)


@contextmanager
def _turn():
    events = []
    token = _trace.set(events)
    try:
        with span("turn"):
            yield
    finally:
        _trace.reset(token)
        try:
            line = json.dumps({"turn": uuid4().hex, "events": events}, separators=(",", ":"))
            with open(_OUTPUT, "a", encoding="utf-8") as output:
                output.write(line + "\n")
        except (OSError, ValueError):
            # 診断先の障害で応答や本来の例外を失わない。
            pass


def turn():
    if not _OUTPUT or _trace.get() is not None:
        return nullcontext()
    return _turn()


def trace_agent(source):
    """yield 間で呼び出し元の ContextVar を汚さず、別スレッドからの再開にも対応。"""
    if not _OUTPUT:
        yield from source
        return

    def consume():
        with turn(), span("agent"):
            yield from source

    context = copy_context()
    iterator = consume()
    sentinel = object()
    try:
        while True:
            item = context.run(next, iterator, sentinel)
            if item is sentinel:
                return
            yield item
    finally:
        context.run(iterator.close)


def timed(stage):
    def decorate(func):
        @wraps(func)
        def call(*args, **kwargs):
            if _trace.get() is None:
                return func(*args, **kwargs)
            with span(stage):
                return func(*args, **kwargs)
        return call
    return decorate


def stream(llm, messages, model):
    if _trace.get() is None:
        return llm.stream(messages)
    return _chunks(llm, messages, model_kind(model))


def _chunks(llm, messages, kind):
    # 終端の後処理時間を含めず、実際のチャンク到着時刻を残す。
    start = monotonic()
    last = None
    complete = False
    try:
        for chunk in llm.stream(messages):
            now = monotonic()
            if last is None:
                _record("first_chunk", start, now, True, kind)
            last = now
            yield chunk
        complete = last is not None
    finally:
        if last is None:
            _record("first_chunk", start, monotonic(), False, kind)
        _record("last_chunk", start, last if complete else monotonic(), complete, kind)


@contextmanager
def timed_lock(lock):
    with span("lock_wait"):
        lock.acquire()
    try:
        yield
    finally:
        lock.release()


def record_decision(model, mode, elapsed, route, scores, current):
    """判定比較用の固定スキーマ。候補の文字列や例外、設定は取り込まない。"""
    from agent.decision_client import INTENTS, MODEL_IDS
    if (model not in MODEL_IDS or mode not in ("active", "shadow")
            or route not in ("skip", "classified", "local", "enrich", "failure")):
        return
    event = {"stage": "decision_api", "model": model, "mode": mode,
             "ms": round(elapsed * 1000, 3), "ok": route != "failure", "route": route}
    if scores is not None and scores.intent in INTENTS:
        event.update(need=scores.need, sufficient=scores.sufficient,
                     intent=scores.intent, confidence=scores.confidence)
    if current is not None:
        event.update(current_search=current.search, current_failed=current.failed)
    trace = _trace.get()
    if trace is not None:
        trace.append(event)
    elif mode == "shadow":
        # 計測ファイルを指定しない観測時も、判定結果の匿名行だけを残す。
        try:
            print(json.dumps(event, allow_nan=False))
        except (ValueError, OSError):
            pass
