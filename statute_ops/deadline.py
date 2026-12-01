"""Bound blocking operations by the current worker's state deadline."""

import time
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
