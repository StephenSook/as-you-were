"""The guest's own program on Linux loopback, for every test here."""
import os
from pathlib import Path
import selectors
import signal
import subprocess
import sys

import pytest


@pytest.fixture
def service(tmp_path):
    children = []

    def start():
        child = subprocess.Popen(
            [sys.executable, str(Path(__file__).with_name("work.py")), "0"],
            cwd=tmp_path, stdout=subprocess.PIPE,
            env={"PATH": os.environ["PATH"]},
        )
        children.append(child)
        with selectors.DefaultSelector() as ready:
            ready.register(child.stdout, selectors.EVENT_READ)
            assert ready.select(5)
        return f"localhost:{int(child.stdout.readline())}"

    start.children = children
    try:
        yield start
    finally:
        for child in children:
            child.send_signal(signal.SIGCONT)  # One that a test stopped would not end.
            child.terminate()
            child.wait(timeout=5)
