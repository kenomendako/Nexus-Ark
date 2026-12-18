"""呼び出し元に対して読み取りを一つだけ先行させる。待ち行列は作らない。"""
from concurrent.futures import CancelledError, ThreadPoolExecutor, wait
from contextvars import copy_context
from threading import BoundedSemaphore, Event
from typing import Callable, TypeVar

_MAX_READERS = 4
_pool = ThreadPoolExecutor(max_workers=_MAX_READERS, thread_name_prefix="chat-read")
_slots = BoundedSemaphore(_MAX_READERS)
A = TypeVar("A")
B = TypeVar("B")
Checkpoint = Callable[[], None]


def pair(foreground: Callable[[], A], read: Callable[[Checkpoint], B],
         checkpoint: Checkpoint) -> tuple[A, B]:
    """読み取り側に停止スコープと計測を引き継ぐ。満員なら同じ順序で直列実行。"""
    checkpoint()
    if not _slots.acquire(blocking=False):
        primary = foreground()
        checkpoint()
        secondary = read(checkpoint)
        checkpoint()
        return primary, secondary

    stopped = Event()

    def check():
        if stopped.is_set():
            raise CancelledError()
        checkpoint()

    def run():
        check()
        return read(check)

    try:
        future = _pool.submit(copy_context().run, run)
        try:
            primary = foreground()
            checkpoint()
            while not future.done():
                wait([future], timeout=0.025)
                checkpoint()
            return primary, future.result()
        finally:
            stopped.set()
            if not future.cancel():
                wait([future])
    finally:
        _slots.release()
