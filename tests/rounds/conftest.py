"""The guest's own program on Linux loopback, for every test here."""
import os
from pathlib import Path
import selectors
import subprocess
import sys

import pytest

import judge
import run
from stand import Stand
import witness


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

    try:
        yield start
    finally:
        for child in children:
            child.terminate()
            child.wait(timeout=5)


@pytest.fixture(scope="session")
def checker(tmp_path_factory):
    target = tmp_path_factory.mktemp("go") / "recheck"
    subprocess.run(["go", "build", "-o", target, Path(__file__).with_name("recheck.go")],
                   check=True, timeout=90)
    return target


def play(folder, count, *cases, recovery=None, **kind):
    """The rounds of run.py from end to end, with only the server played."""
    root = folder / "rounds"
    root.mkdir()
    rig = Stand(folder, **kind)
    bound = (folder, 1, 1)
    try:
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(run, "target", lambda rig: bound)
            patch.setenv("AYW_COMMIT", "0" * 40)
            for module in (witness, judge, run) if recovery else ():
                patch.setattr(module, "RECOVERY", recovery)
            trials = [t for t in run.schedule(*run.catalog(), count) if t["case"] in cases]
            run.rounds(rig, bound, trials, root)
    finally:
        rig.stop()
    return root


@pytest.fixture(scope="session")
def played(tmp_path_factory):
    """Two rounds of each case as plain virtax answers them, in the form that is written today."""
    return play(tmp_path_factory.mktemp("played"), 2, "live", "restart", "panic", new=True)


@pytest.fixture(scope="session")
def silence(tmp_path_factory):
    """A server that comes back without its guest."""
    return play(tmp_path_factory.mktemp("silence"), 1, "panic", recovery=2) / "1-panic"


@pytest.fixture
def stand(tmp_path):
    rigs = []

    def make(**kind):
        folder = tmp_path / f"server-{len(rigs)}"
        folder.mkdir()
        rigs.append(Stand(folder, **kind))
        return rigs[-1]

    try:
        yield make
    finally:
        for rig in rigs:
            rig.stop()
