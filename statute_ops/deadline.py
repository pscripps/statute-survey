"""Bound blocking operations by the current worker's state deadline."""

import signal
import threading
import time
from contextlib import contextmanager
from contextvars import ContextVar

worker_deadline = ContextVar("worker_deadline", default=None)


def bounded_timeout(seconds):
    deadline = worker_deadline.get()
    if deadline is None:
        return seconds
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("State deadline exceeded")
    return min(seconds, remaining)


@contextmanager
def pause_deadline():
    deadline = worker_deadline.get()
    started = time.monotonic()
    alarm = (
        signal.alarm(0) if threading.current_thread() is threading.main_thread() else 0
    )
    token = worker_deadline.set(None)
    try:
        yield
    finally:
        worker_deadline.reset(token)
        if deadline is not None:
            worker_deadline.set(deadline + (time.monotonic() - started))
        if alarm:
            signal.alarm(alarm)
