"""Deadlines and cleanup for one Linux test session."""
from contextlib import contextmanager
import signal
import subprocess
import threading

STARTUP = 600
RECOVERY = 120
SHUTDOWN = 30
# A whole crash round. One reply alone may take the recovery time, so a round has to take longer.
ROUND = 300


def bounded(argv, timeout=RECOVERY):
    if not 0 < timeout <= STARTUP:
        raise ValueError("timeout")
    return subprocess.run(argv, stdin=subprocess.DEVNULL, capture_output=True, check=True,
                          timeout=timeout).stdout


def interrupted(signum, frame):
    raise KeyboardInterrupt(signal.Signals(signum).name)


@contextmanager
def session(run):
    if __package__:
        from .owned import Owned
    else:
        from owned import Owned

    owner = Owned.create(run)
    main = threading.current_thread() is threading.main_thread()
    if main:
        # A lost SSH login sends SIGHUP. Under nohup it is ignored, and stays so.
        previous = {s: signal.signal(s, interrupted) for s in (signal.SIGTERM, signal.SIGHUP)
                    if signal.getsignal(s) != signal.SIG_IGN}
    try:
        yield owner
    finally:
        try:
            leftovers = owner.stop()
            if leftovers:
                raise RuntimeError("cleanup incomplete: " + ", ".join(leftovers))
        finally:
            if main:
                for s, handler in previous.items():
                    signal.signal(s, handler)


class Deadline(Exception):
    """An expired phase must escape handlers for a single lost reply."""


def startup():
    return deadline("startup", STARTUP)


def recovery():
    return deadline("recovery", ROUND)


@contextmanager
def deadline(phase, seconds):
    if not 0 < seconds <= STARTUP:
        raise ValueError("phase timeout")
    def expired(signum, frame):
        raise Deadline(phase)
    if signal.getitimer(signal.ITIMER_REAL)[0]:
        raise RuntimeError("phase timer already in use")
    old = signal.signal(signal.SIGALRM, expired)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)
