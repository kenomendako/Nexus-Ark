"""自動想起の補強専用。期限後に残る同期 SDK の呼び出しも枠に含める。"""

from concurrent.futures import Future, wait
from contextvars import copy_context
from threading import BoundedSemaphore, Thread
from time import monotonic


DECISION_SECONDS = 2.0
_slots = BoundedSemaphore(4)


def run_decision(operation, checkpoint, timeout_seconds=DECISION_SECONDS):
    """補強結果だけを返す。待機側だけが検索を開始できる。"""
    checkpoint()
    deadline = monotonic() + timeout_seconds
    context = copy_context()
    result = Future()

    def check_deadline():
        checkpoint()
        if monotonic() >= deadline:
            raise TimeoutError("検索判断の期限切れ")

    def run():
        try:
            check_deadline()
            result.set_result(operation(check_deadline))
        except BaseException as error:
            result.set_exception(error)
        finally:
            slots.release()

    # 同期通信を強制終了できない場合も、後続ターンを待ち行列に積まない。
    slots = _slots
    if not slots.acquire(blocking=False):
        raise TimeoutError("検索判断の同時実行上限")
    try:
        Thread(target=context.run, args=(run,), daemon=True, name="retrieval-decision").start()
    except BaseException:
        slots.release()
        raise

    while not result.done():
        check_deadline()
        wait([result], timeout=min(0.05, max(0.0, deadline - monotonic())))
    check_deadline()
    return result.result()
