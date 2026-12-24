"""The guest's own program on Linux loopback, for every test here."""
import json
import os
from pathlib import Path
import selectors
import shutil
import subprocess
import sys
import tempfile

import pytest

import judge
import record
import run
from stand import PROCESSORS, Stand
import witness

MEMORY = Path("/dev/shm")


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    """The files of a played round lie in memory. A witness has each line on the disk before it asks for the next one.
    Where the disk is slow it pauses for that, and a crash that falls into the pause meets no request."""
    if config.option.basetemp is None and os.access(MEMORY, os.W_OK):
        config.option.basetemp = tempfile.mkdtemp(prefix="ayw-rounds-", dir=MEMORY)
        config.add_cleanup(lambda: shutil.rmtree(config.option.basetemp, ignore_errors=True))


@pytest.fixture
def service(tmp_path):
    children = []

    def start(folder=tmp_path):
        child = subprocess.Popen(
            [sys.executable, "-c", PROCESSORS + "import runpy, sys\n"
             "runpy.run_path(sys.argv.pop(1), run_name='__main__')",
             str(Path(__file__).with_name("work.py")), "0"],
            cwd=folder, stdout=subprocess.PIPE,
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


@pytest.fixture
def replay(checker, tmp_path):
    """What both judges say about the files of a round, also if some are missing. They have to
    agree in everything. The answer is the verdict with its foremost reason, or `all` of it."""
    def both(raw, all=False):
        packed = tmp_path / "packed"
        shutil.rmtree(packed, ignore_errors=True)
        packed.mkdir()
        for p in raw.iterdir():
            shutil.copy(p, packed / record.RAW.get(p.name, p.name))
        try:
            meta = json.loads((raw / "meta.json").read_text())
            (packed / "cases.json").write_bytes(record.line([meta["trial"]]))
        except (OSError, ValueError, KeyError):
            pass
        record.seal(packed)
        python, other = judge.report(raw), record.go(checker, packed)
        assert python == other
        return python if all else (python["verdict"], python["reasons"][0])
    return both


def change(path, name, mutate):
    """Edit the rows of one file of a round."""
    file = path / name
    rows = [json.loads(line) for line in file.read_text().splitlines()]
    mutate(rows)
    file.write_text("".join(json.dumps(r) + "\n" for r in rows))


SEEDS = [350397805, 1596285792]  # The same rounds each time.


def play(folder, count, *cases, recovery=None, suite="A", **kind):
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
            trials = [t for t in run.schedule(run.catalog(), SEEDS[:count], rig.takeover, suite)
                      if t["case"] in cases]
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


@pytest.fixture(scope="session")
def hushed(tmp_path_factory):
    """No crash. The guest stands still, or only its old connection brings nothing more."""
    return play(tmp_path_factory.mktemp("hushed"), 1, "stopped", "cut", recovery=2, suite="S")


@pytest.fixture(scope="session")
def recovered(tmp_path_factory):
    """PLAYED, on Linux loopback: two crashes that the guest survives, one for each side that speaks
    first. Made anew for each run of the tests and never saved: a record of a real one comes from
    a real server only."""
    return play(tmp_path_factory.mktemp("recovered"), 2, "panic", away=1, takeover=True, lingers=0.1, boots=2)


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
