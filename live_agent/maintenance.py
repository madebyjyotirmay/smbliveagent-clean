"""Admission control for resetting the single local demo database."""
from contextlib import contextmanager
from threading import Lock

_lock = Lock()
_busy = 0
_resetting = False


def resetting():
    with _lock:
        return _resetting


@contextmanager
def operation():
    global _busy
    with _lock:
        if _resetting:
            raise ValueError('Demo reset is in progress; wait for it to finish')
        _busy += 1
    try:
        yield
    finally:
        with _lock:
            _busy -= 1


def run_sync(function, *args, **kwargs):
    # The worker owns admission until it really finishes, even if its awaiting
    # coroutine disconnects or is canceled.
    with operation():
        return function(*args, **kwargs)


def begin_reset():
    global _resetting
    with _lock:
        if _resetting or _busy:
            raise ValueError('End voice sessions and wait for active analysis, edits or planning before resetting')
        _resetting = True


def end_reset():
    global _resetting
    with _lock:
        _resetting = False
