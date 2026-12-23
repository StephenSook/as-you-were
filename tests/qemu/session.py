"""Deadlines and cleanup for one Linux test session."""
from contextlib import contextmanager
import signal
import subprocess
import threading

STARTUP = 600
RECOVERY = 120
SHUTDOWN = 30


def bounded(argv, timeout=RECOVERY):
    if not 0 < timeout <= STARTUP:
        raise ValueError("timeout")
    return subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, check=True,
                          timeout=timeout).stdout


def interrupted(signum, frame):
    raise InterruptedError(signal.Signals(signum).name)


@contextmanager
def session(run):
    if __package__:
        from .owned import Owned
    else:
        from owned import Owned

    owner = Owned.create(run)
    main = threading.current_thread() is threading.main_thread()
    if main:
        previous = signal.signal(signal.SIGTERM, interrupted)
    try:
        yield owner
    finally:
        try:
            leftovers = owner.stop()
            if leftovers:
                raise RuntimeError("cleanup incomplete: " + ", ".join(leftovers))
        finally:
            if main:
                signal.signal(signal.SIGTERM, previous)


@contextmanager
def startup():
    """Set a total setup deadline in addition to each child timeout."""
    def expired(signum, frame):
        raise TimeoutError("startup")
    if signal.getitimer(signal.ITIMER_REAL)[0]:
        raise RuntimeError("startup timer already in use")
    old = signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, STARTUP)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)
