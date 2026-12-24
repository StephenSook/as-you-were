"""The guest's own program on Linux loopback, for every test here."""
import json
import os
from pathlib import Path
import selectors
import shutil
import subprocess
import sys

import pytest

import judge
import record
import run
from stand import PROCESSORS, Stand
import witness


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


def recount(path):
    """The counters of TCP as they have to be for what the files of this round say now. For tests that
    change what was asked and answered on purpose, and for rounds that were recorded without counters."""
    r = judge.Round(path)
    now = {name: dict(sent=0, read=0, acked=1, received=0, resent=0, segs_out=1, segs_in=1, state=1,
                      socket=n, ends=str(n) * 64) for n, name in enumerate(judge.TCP, 1)}
    lines = [dict(now, count=0, t_ms=r.stamps["open"])]
    for n, (m, a) in enumerate(r.pairs, 1):
        if a["op"] == "finish":
            break
        question = {k: m[k] for k in ("op", "count", "nonce", "wait_ms") if k in m}
        sent = [0, 0] if m["op"] == "pulse" else [len(json.dumps(question)) + 1, 32]
        read = [600, len(json.dumps(dict(count=n, chain=r.chains[n-1]))) + 1]
        for name, out, back in zip(judge.TCP, sent, read):
            now[name] = dict(now[name], **{k: now[name][k] + more for k, more in dict(
                sent=out, acked=out, read=back, received=back, segs_out=1, segs_in=1).items()})
        lines.append(dict(now, count=n, t_ms=a["t_ms"]))
    (path / "tcp.jsonl").write_bytes(b"".join(map(record.line, lines)))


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
