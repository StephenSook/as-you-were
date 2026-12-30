"""The guest's own program on Linux loopback, for every test here."""
import json
import os
from pathlib import Path
import selectors
import shutil
import socket
import struct
import subprocess
import sys
import tempfile

import pytest

import judge
import packets
import record
import run
from stand import PROCESSORS, Stand
import witness

MEMORY = Path("/dev/shm")


@pytest.hookimpl(tryfirst=True)
def pytest_configure(config):
    """The files of a played round lie in memory. The guest has each number on its disk before it answers, so where
    that is slow each answer is, and these tests are about times."""
    if config.option.basetemp is None and os.access(MEMORY, os.W_OK):
        config.option.basetemp = config.played = tempfile.mkdtemp(prefix="ayw-rounds-", dir=MEMORY)


def put_away(played, failed, kept=None):
    """The files of a run go, and those of one that failed go to the disk: they show why. In memory they would stay
    until somebody starts this computer again. An empty disk of a test stays empty there and takes no room.
    AYW_KEPT_DIR names the folder for them, so that a computer can keep them off a drive that is nearly full."""
    if failed:
        kept = kept or os.environ.get("AYW_KEPT_DIR", "/var/tmp")
        kept = tempfile.mkdtemp(prefix="ayw-rounds-", dir=kept)
        if subprocess.run(["cp", "-a", "--sparse=always", played, kept]).returncode:
            shutil.rmtree(kept, ignore_errors=True)
            return played  # There is no room for them, so they stay where they are.
    shutil.rmtree(played, ignore_errors=True)
    return os.path.join(kept, os.path.basename(played)) if failed else None


def pytest_unconfigure(config):
    played = getattr(config, "played", None)
    if played and os.path.isdir(played):
        kept = put_away(played, getattr(config, "failed", False))
        if kept:
            print("the files of the played rounds are kept in", kept)


def pytest_sessionfinish(session, exitstatus):
    session.config.failed = session.testsfailed > 0


collect_ignore_glob = ["*/*_test.py"]  # Programs of other tests, which the job "text" runs.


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


def apart(source, folder):
    """A copy of one round, to be changed and packed. The plan of its run lies beside it, as in the run."""
    shutil.copy(source.parent / "cases.json", folder)
    return shutil.copytree(source, folder / "raw")


def recount(path):
    """The counters of TCP as they have to be for what the files of this round say now. For tests that
    change what was asked and answered on purpose, and for rounds that were recorded without counters."""
    r = judge.Round(path)
    now = {name: dict(sent=0, read=0, acked=1, received=0, resent=0, segs_out=1, segs_in=1, state=1, unread_ms=0,
                      socket=n, ends=str(n) * 64) for n, name in enumerate(judge.TCP, 1)}
    lines = [dict(now, count=0, t_ms=r.stamps["open"])]
    for n, (m, a) in enumerate(r.pairs, 1):
        if a["op"] == "finish":
            break
        question = {k: m[k] for k in ("op", "count", "nonce", "wait_ms") if k in m}
        sent = [0, 0] if m["op"] == "pulse" else [len(json.dumps(question)) + 1, 32]
        read = [judge.answered_with(a), len(json.dumps(dict(count=n, chain=r.chains[n-1]))) + 1]
        for name, out, back in zip(judge.TCP, sent, read):
            now[name] = dict(now[name], **{k: now[name][k] + more for k, more in dict(
                sent=out, acked=out, read=back, received=back, segs_out=1, segs_in=1).items()})
        lines.append(dict(now, count=n, t_ms=a["t_ms"]))
    (path / "tcp.jsonl").write_bytes(b"".join(map(record.line, lines)))


def renew(path):
    """A crash round of form 4, with what form 5 wants beside it. It is a test of what the judges say about
    the crash itself, and no round that counts."""
    change(path, "meta.json", lambda rows: rows[0].update(schema=5, rig="qemu"))

    def ran(rows):
        for row in rows:
            if row["step"] in ("second_linux", "kernel_changed"):
                row["data"]["up_ms"] = 1000
    change(path, "events.jsonl", ran)
    meta, = record.rows(path / "meta.json")
    console = path / f"console-{meta['server']}.log"
    console.write_text(f"[    1.000000] as-you-were round {meta['event_id']}\n" + console.read_text())
    recount(path)


def form_5(path):
    """The same round as the form before said it."""
    def older(rows):
        rows[0].update(schema=5)
    change(path, "meta.json", older)
    change(path, "guest.jsonl", lambda rows: [row.pop("found", None) for row in rows])


@pytest.fixture(scope="session", autouse=True)
def without_packets():
    """Root may read packets, and others may not. The tests play the same rounds for both of them, without. `seen` has
    those with packets, in a network of its own."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(packets.Capture, "__init__", lambda self, *_: vars(self).update(writer=None, said=None))
        yield


@pytest.fixture(autouse=True)
def only_folders_that_are_there_are_shut():
    """key_search.py and elsewhere.py shut the folder of a round until their program ends, and here one program runs all tests. pytest can
    take the folder of a test away once it is over, and the next one gets another folder of the same name."""
    yield
    for name, known in (("key_search", "SHUT"), ("elsewhere", "OVER")):
        if shut := getattr(sys.modules.get(name), known, None):
            shut.intersection_update([folder for folder in shut if folder.exists()])
            shut.add(Path(os.devnull) / "nothing")  # With none in it key_search.py would have Python watch once more.


SEEDS = [350397805, 1596285792]  # The same rounds each time. The caller speaks first in the first one.


def play(folder, count, *cases, recovery=None, suite="A", prepare=None, one_server=False, row=None, **kind):
    """The rounds of run.py from end to end, with only the server played. One that holds a second Linux is
    another one after each crash, as if it had been restarted, unless it has to be `one_server` for all. `row` is the seed
    of a row of crashes."""
    root = folder / "rounds"
    root.mkdir()
    trials = [t for t in run.schedule(run.catalog(), SEEDS[:count], kind.get("takeover", False), suite)
              if t["case"] in cases]
    if row:
        trials, one_server = list(run.in_a_row(run.catalog(), row, count)), True
        witness.save(root / "row.json", dict(seed=row, crashes=count), "x")
    witness.save(root / "cases.json", trials, "x")
    parts = [[]]
    for trial in trials:
        parts[-1].append(trial)
        if trial["case"] == "panic" and trial["takeover"] and not one_server:
            parts.append([])
    for part in filter(None, parts):
        place = folder / f"server-{part[0]['round']}-{part[0]['case']}"
        place.mkdir(0o700)
        rig = Stand(place, **kind)
        rig.orders = folder / "orders.jsonl"
        if prepare:
            prepare(rig)
        bound = run.target(rig) if rig.kind == "metal" else (place, dict(qemu_pid=1, start_ticks=1))
        try:
            with pytest.MonkeyPatch.context() as patch:
                if rig.kind == "qemu":  # There is no such process.
                    patch.setattr(run, "target", lambda rig, bound=bound: bound)
                # These tests also run in a copy without git, and in a tree that is being worked on.
                patch.setattr(run, "origin", lambda: ("0" * 40, True))
                for module in (witness, judge, run) if recovery else ():
                    patch.setattr(module, "RECOVERY", recovery)
                run.rounds(rig, bound, part, root, look=run.looks_of(rig, root) if row else None)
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
def untold(tmp_path_factory):
    """The guest starts anew after a crash, and the caller hears that its old connections are gone only when it has
    given up. In `played` that comes after a while, and on a crowded computer the caller still waits by then."""
    rigs, farewell = [], witness.Witness.farewell

    def prepare(rig):
        rig.tells = None
        rigs.append(rig)

    def given_up(caller):
        rigs[0].children[-2].kill()
        farewell(caller)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(witness.Witness, "farewell", given_up)
        return play(tmp_path_factory.mktemp("untold"), 1, "panic", new=True, prepare=prepare) / "1-panic"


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


@pytest.fixture(scope="session")
def metal(tmp_path_factory):
    """PLAYED: the same crashes as `recovered`, with what the driver of a real server gives."""
    return play(tmp_path_factory.mktemp("metal"), 2, "live", "panic", away=1, takeover=True, lingers=0.1,
                boots=2, kind="metal")


def with_new_worker(finds=0.3):
    def prepare(rig):
        rig.new_worker, rig.finds = True, finds
    return prepare


@pytest.fixture(scope="session")
def restarted(tmp_path_factory):
    """PLAYED: the same crashes as `recovered`, met by a machine that is older than virtax's worker."""
    return play(tmp_path_factory.mktemp("restarted"), 2, "live", "panic", away=1, takeover=True, lingers=0.1, boots=2,
                prepare=with_new_worker())


@pytest.fixture
def stand(tmp_path):
    rigs = []

    def make(**kind):
        folder = tmp_path / f"server-{len(rigs)}"
        folder.mkdir(0o700)
        rigs.append(Stand(folder, **kind))
        return rigs[-1]

    try:
        yield make
    finally:
        for rig in rigs:
            rig.stop()


SURVIVED = dict(cases=["panic"], away=1, takeover=True, lingers=0.1, boots=2)
SEEN = dict(calm=dict(cases=["live"]), survived=SURVIVED, blind=SURVIVED, plain=dict(cases=["panic"], new=True),
            damaged=dict(cases=["live"]), broken=SURVIVED, no_card=SURVIVED)


@pytest.fixture(scope="session")
def seen(tmp_path_factory):
    """Rounds of run.py in which the caller may read packets. In `blind` it may not."""
    folder = tmp_path_factory.mktemp("seen")
    alone = ["unshare", "-rn"]
    if subprocess.run([*alone, "true"], capture_output=True).returncode:
        alone = ["sudo", "-n", "unshare", "-n"]
    # Root does not see what an ordinary user has installed for itself.
    alone += ["env", "PYTHONPATH=" + os.pathsep.join(filter(None, sys.path))]
    script = 'ip link set lo up; "$@" calm survived plain damaged broken no_card && exec setpriv --bounding-set=-net_raw "$@" blind'
    subprocess.run([*alone, "sh", "-ec", script, "sh", sys.executable, "-B", __file__, folder], check=True, timeout=170)
    if "sudo" in alone:
        subprocess.run(["sudo", "-n", "chown", "-R", f"{os.getuid()}:{os.getgid()}", folder], check=True)
    return {name: folder / name / "rounds" / f"1-{kind['cases'][0]}" for name, kind in SEEN.items()}


def damage(capture, path, start, address, ports):
    """Packets for a port of ours that are none: a head of IP that is too short with a good one of TCP behind it, no
    head of TCP at all, and a head of TCP that says that it is shorter or longer than it is."""
    port = struct.pack(">H", ports[0])
    ip = b"\x45\0\0\x28\0\0\0\0\x40\6\0\0\x7f\0\0\1\x7f\0\0\1"
    short, cut = b"\x42" + ip[1:10] + port + ip[12:] + b"\x50" + bytes(19), ip[:3] + b"\x18" + ip[4:] + port * 2
    with socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM, 0) as wire:
        for packet in (short, cut, *(ip + port * 2 + bytes(8) + words + bytes(7) for words in (b"\x10", b"\xf0"))):
            wire.sendto(packet, ("lo", 0x0800))


if __name__ == "__main__":
    # What is done to a program that writes the packets, right after its start.
    begin, card = packets.Capture.__init__, packets.card
    after = dict(damaged=damage, broken=lambda capture, *_: capture.writer.kill())
    for name in sys.argv[2:]:
        kind = dict(SEEN[name])
        where = Path(sys.argv[1]) / name
        where.mkdir()
        packets.Capture.__init__ = lambda *a, name=name: (begin(*a), after.get(name, lambda *_: None)(*a))[0]
        packets.card = (lambda _: None) if name == "no_card" else card
        play(where, 1, *kind.pop("cases"), **kind)
