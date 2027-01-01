"""The two moments of moments.sh: is a crash outside of its moment told as one, and a loss as a loss?"""
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tarfile
import threading

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import moments  # noqa: E402

RECORDED = HERE.parents[1] / "results/moments"
MACHINE, VALUE, SEC = "mch_0123456789abcdef0123", "0123456789abcdef0123456789abcdef", 10**9
BOOTS = [f"{x}0000000-0000-4000-8000-000000000000" for x in range(1, 5)]
WAITED = f"[   77.0] virtax-worker[1]: INFO virtax_worker::inside: init did not answer the first begin; trying again: init did not answer within 20s machine={MACHINE}\n"
BEGAN = f"[   99.0] virtax-worker[1]: INFO virtax_worker::inside: init began what the machine runs machine={MACHINE} began=\"{MACHINE}\" tries=2 took_ms=1\n"
RUNS = "14,402,75847939,-;virtax-init: INFO the command runs pid=62"
CRASH = 1798754880.0  # the crash by the clock of this computer, and the machine began 80 s before that
ORDERED = "[   90.1] Kernel panic - not syncing: sysrq triggered crash\n"
BROKEN = "[    3.1] Kernel panic - not syncing: Fatal local machine check\n"
STOPPED = "raise-first: all 4 processors of the dead Linux stopped, 975 ms ago; processor 2 had crashed\n"
STORAGE = "raise-next:   1319 ms the storage server is started\n"
ON = f"raise-next:   2490 ms machine {MACHINE} goes on\n"


def proof(q):
    return hashlib.sha256(f"{VALUE} {q}".encode()).hexdigest()


def rows(path, said):
    path.write_text("".join(json.dumps(x) + "\n" for x in said))


def once(at, answer):
    """The file of a caller who asks until one connection is answered."""
    return [{"ns": at, "asked": {"q": 1}}, {"ns": at + 1, "answer": {"q": 1, **answer}}, {"ns": at + 2, "end": "answered"}]


NOTHING = [{"ns": 1100 * SEC, "end": "ConnectionRefusedError: Connection refused"}]


def packed(folder, **meta):
    (folder / "faults.txt").write_text("")
    meta = {"processor": "AMD EPYC 9V74 80-Core Processor", "machine": MACHINE, "value": VALUE, "crash_ns": 100 * SEC, "phase": "running", "up_seconds": 900, "clock_ahead": 2,
            "server_boot_before": BOOTS[2], "server_boot_after": BOOTS[3], **meta}
    (folder / "meta.json").write_text(json.dumps(meta))
    names = sorted(x.name for x in folder.iterdir() if x.name != "SHA256SUMS")
    (folder / "SHA256SUMS").write_text("".join(f"{hashlib.sha256((folder / x).read_bytes()).hexdigest()}  {x}\n" for x in names))
    return folder


def start(folder, begun=(0,), init=(RUNS,), since=-80, worker=WAITED, console=ORDERED + STOPPED + STORAGE + ON, first=True, end=0, again=None, **meta):
    """A round of the kind start. begun: the start of the machine in which each start of the program was. since: when the first of these
    machines began, in seconds from the crash."""
    lines = [{"boot": BOOTS[life], "pid": 62, "utc": CRASH + 2 + (since if not life else 300) + 90, "up": 90, "init": [RUNS]} for life in begun]

    def told(life):
        return {"count": 1, "boot": BOOTS[life], "proof": None, "disk": 0, "begun": lines, "init": list(init), "up": 99}

    folder.mkdir()
    rows(folder / "late.jsonl", [{"ns": 99 * SEC, "utc": CRASH - 1, "seen": "x"}, {"ns": 100 * SEC, "utc": CRASH, "ordered": "sysrq"}, {"ns": 101 * SEC, "utc": CRASH + 1, "panic": "x"}])
    (folder / "worker.txt").write_text(worker)
    (folder / "console-1.txt").write_text(console)
    rows(folder / "after.jsonl", once(110 * SEC, told(0)) if first else NOTHING)
    rows(folder / "end.jsonl", NOTHING if end is None else once(200 * SEC, told(end)))
    if again is not None:
        rows(folder / "again.jsonl", once(300 * SEC, told(again)))
    return packed(folder, kind="start", **meta)


def back(folder, console=ORDERED + STOPPED + STORAGE + BROKEN, disk=30, answered=30, new=None, **meta):
    """A round of the kind back: the caller got so many answers before the first crash, and the disk has numbers up to `disk`."""
    folder.mkdir()
    (folder / "console-1.txt").write_text(console)
    rows(folder / "second.jsonl", [{"ns": 102 * SEC, "seen": "the storage server is started"}, {"ns": 102 * SEC, "ordered": 2, "said": ""}, {"ns": 103 * SEC, "panic": "x"}])
    old = []
    for q in range(1, answered + 1):
        old += [{"ns": 50 * SEC + 2 * q, "asked": {"q": q, **({"keep": VALUE} if q == 1 else {})}},
                {"ns": 50 * SEC + 2 * q + 1, "answer": {"q": q, "count": q, "boot": BOOTS[0], "proof": proof(q)}}]
    rows(folder / "caller.jsonl", [*old, {"ns": 60 * SEC, "asked": {"q": answered + 1}}, {"ns": 170 * SEC, "end": "ConnectionResetError: Connection reset by peer"}])
    anew = {"count": 1, "boot": BOOTS[1], "proof": None, "disk": disk, "begun": [{"boot": BOOTS[0], "init": []}, {"boot": BOOTS[1], "init": []}], "init": []}
    rows(folder / "after.jsonl", NOTHING if new == {} else once(160 * SEC, {**anew, **(new or {})}))
    return packed(folder, kind="back", **meta)


def word(folder):
    return moments.judge(folder)[1]


def test_a_program_that_was_started_once_and_answers_is_the_only_good_end(tmp_path):
    assert word(start(tmp_path / "a")) == "started once"
    # init had started it before the crash already. The worker did not know. The machine's clock says it: 75.8 s after its own start.
    assert "began 80.0 s before the crash, and init started the program 4.2 s before it" in moments.judge(tmp_path / "a")[3]
    assert word(start(tmp_path / "b", since=-70)) == "started once"
    assert "init started the program 5.8 s after it" in moments.judge(tmp_path / "b")[3]
    assert moments.check([tmp_path / "a", tmp_path / "b"]) == 0


def test_a_second_start_in_the_same_machine_is_told_also_when_the_machine_has_ended_by_it(tmp_path):
    twice = (0, 0)
    assert word(start(tmp_path / "a", begun=twice)) == "started twice"
    # init says so, and the second one ended before it could write its line.
    assert word(start(tmp_path / "c", init=[RUNS, RUNS])) == "started twice"
    # The machine had ended, and the test started it again to read its disk: that is one more line, of another start of the machine.
    ended = start(tmp_path / "b", begun=[*twice, 1], first=False, end=None, again=1, phase="stopped")
    kind, said, _, told = moments.judge(ended)
    assert (kind, said) == ("start", "started twice") and "2 starts" in told and "stopped" in told
    assert moments.check([tmp_path / "a", tmp_path / "b"]) == 1


def test_a_machine_that_did_not_go_on_is_a_loss_and_not_a_gap(tmp_path):
    assert word(start(tmp_path / "a", console=ORDERED + STOPPED + STORAGE)) == "did not go on"
    assert word(start(tmp_path / "b", first=False, end=None)) == "did not go on"
    # The machine that answers began after the crash: it was started again from its disk.
    assert word(start(tmp_path / "c", since=8)) == "did not go on"
    # The server gave no login any more.
    assert word(start(tmp_path / "e", console=ORDERED, first=False, end=None, server_boot_after="")) == "did not go on"
    # Started once, and silent at the end.
    assert word(start(tmp_path / "d", end=None, again=1, begun=(0, 1))) == "did not go on"
    assert moments.check([tmp_path / x for x in "abcd"]) == 1


def test_a_crash_outside_of_the_start_is_not_hit(tmp_path):
    assert word(start(tmp_path / "a", worker=WAITED + BEGAN)) == "not hit"
    assert word(start(tmp_path / "b", worker="")) == "not hit"
    # The words are of another machine.
    assert word(start(tmp_path / "c", worker=WAITED.replace("mch_0", "mch_9"))) == "not hit"
    assert word(start(tmp_path / "d", not_hit="init had answered before the worker had waited 20 s")) == "not hit"
    assert moments.check([tmp_path / x for x in "abcd"]) == 2


def test_a_second_crash_in_the_comeback(tmp_path, capsys):
    assert word(back(tmp_path / "a")) == "started from its disk"
    assert word(back(tmp_path / "b", disk=31)) == "started from its disk"  # the question that was on its way
    assert word(back(tmp_path / "c", disk=29)) == "lost a write"
    assert word(back(tmp_path / "d", new={})) == "did not come back"
    # A disk that has nothing of the time before has lost it all.
    assert word(back(tmp_path / "f", new={"begun": [{"boot": BOOTS[1], "init": []}], "disk": 0})) == "lost a write"
    went = {"boot": BOOTS[0], "proof": proof(1), "count": 31, "begun": [{"boot": BOOTS[0], "init": []}]}
    assert word(back(tmp_path / "e", new=went)) == "went on"
    assert moments.check([tmp_path / x for x in "abcde"]) == 1
    assert "back, all: 5 rounds, 5 with a verdict: went on 1, started from its disk 2, lost a write 1, did not come back 1, not hit 0, no verdict 0" in capsys.readouterr().out


def test_the_recorded_rounds_are_counted_again(tmp_path, capsys):
    """list.txt and the facts of counted.txt, from the raw files of every counted computer."""
    with tarfile.open(RECORDED / "raw.tar.xz") as packed:
        packed.extractall(tmp_path, filter="data")
    moments.of_computers([tmp_path / "raw"])
    said = capsys.readouterr().out
    assert said == (RECORDED / "list.txt").read_text()
    sums = {line.split(", all: ")[0]: line for line in said.splitlines() if ", all: " in line}
    facts = {x["id"]: x for x in (json.loads(line[5:]) for line in (RECORDED / "counted.txt").read_text().splitlines() if line.startswith("FACT "))}
    for name, (kind, word) in {"moments-start-once": ("start", "started once"), "moments-start-twice": ("start", "started twice"),
                               "moments-start-stayed-away": ("start", "did not go on"), "moments-start-not-judged": ("start", None),
                               "moments-back-from-its-disk": ("back", "started from its disk"), "moments-back-kept-its-memory": ("back", "went on"),
                               "moments-back-lost-a-write": ("back", "lost a write"), "moments-back-not-judged": ("back", None)}.items():
        rounds, judged = map(int, re.search(r"all: (\d+) rounds, (\d+) with a verdict", sums[kind]).groups())
        value, n = (rounds - judged, rounds) if word is None else (int(re.search(rf"{word} (\d+)", sums[kind])[1]), judged)
        fact = facts.pop(name)
        assert (fact["value"], fact["n"]) == (value, n), name
    assert not facts


def test_each_computer_has_a_line(tmp_path, capsys):
    where = "computer {0}, run 5{0}, commit 0, 2026-12-31T22:00:00Z, kinds start@0+2 back@0+0.2\n"
    for number, processor, more in ((1, "AMD EPYC 9V74 80-Core Processor", ""), (2, "Intel(R) Xeon(R) Platinum", "not played: only machines on AMD\n"),
                                    (10, "AMD EPYC 9V74 80-Core Processor", "")):
        (tmp_path / "all" / str(number)).mkdir(parents=True)
        (tmp_path / "all" / str(number) / "computer.txt").write_text(f"{where.format(number)}{processor}, 4 processors, 15989 MiB, Linux 6\n{more}")
    start(tmp_path / "all/1/start")
    back(tmp_path / "all/1/back")
    back(tmp_path / "all/10/back", disk=1)
    assert moments.of_computers([tmp_path / "all"]) == 2
    said = capsys.readouterr().out.splitlines()
    assert [x.split(" | ")[:2] + x.split(" | ")[4:5] for x in said[:5]] == [
        ["1", "51", "STARTED ONCE"], ["1", "51", "STARTED FROM ITS DISK"], ["2", "52", "NOT PLAYED"], ["10", "510", "NO VERDICT"], ["10", "510", "LOST A WRITE"]]
    assert "3 computers in all" in said and "start, all: 2 rounds, 1 with a verdict: started once 1, started twice 0, did not go on 0, not hit 0, no verdict 1" in said


def test_a_second_crash_outside_of_the_comeback_is_not_hit(tmp_path):
    assert word(back(tmp_path / "a", console=ORDERED + STOPPED + STORAGE + ON + BROKEN)) == "not hit"
    assert word(back(tmp_path / "b", console=ORDERED + STOPPED + BROKEN + STORAGE)) == "not hit"
    assert word(back(tmp_path / "c", console=ORDERED + STOPPED + STORAGE)) == "not hit"
    assert word(back(tmp_path / "d", console=ORDERED + STOPPED + STORAGE + ORDERED)) == "not hit"


def test_what_is_not_whole_has_no_verdict(tmp_path):
    changed = start(tmp_path / "a")
    (changed / "worker.txt").write_text("")
    assert word(changed) == "no verdict"
    assert word(start(tmp_path / "b", broke_off="the server was not made")) == "no verdict"
    assert word(start(tmp_path / "c", server_boot_after=BOOTS[2])) == "no verdict"
    assert word(start(tmp_path / "d", console=ORDERED + ORDERED + ON)) == "no verdict"
    assert word(back(tmp_path / "e", answered=19)) == "no verdict"
    assert word(back(tmp_path / "g", new={}, up_seconds=1001)) == "no verdict"  # nobody asked for as long as the round has to
    assert word(tmp_path) == "no verdict"
    faulty = start(tmp_path / "f")
    (faulty / "faults.txt").write_text("segfault at 0 error 45\n")
    (faulty / "SHA256SUMS").write_text((faulty / "SHA256SUMS").read_text().replace(hashlib.sha256(b"").hexdigest(), hashlib.sha256(b"segfault at 0 error 45\n").hexdigest()))
    assert moments.judge(faulty)[1:4:2] == ("no verdict", "the server died of the computer under it (faults.txt)")


@pytest.mark.parametrize("said, code", [(WAITED, 0), (WAITED + BEGAN, 1), (BEGAN, 1), ("", 2), (WAITED.replace("20s", "5s"), 2)])
def test_the_worker_has_waited_or_init_has_answered(tmp_path, said, code):
    (tmp_path / "worker.txt").write_text(said.replace("INFO", "\x1b[32mINFO\x1b[0m"))
    assert moments.late(tmp_path / "worker.txt", MACHINE, 0.3, 0.1, tmp_path / "late.jsonl", tick=0.02) == code


@pytest.mark.parametrize("panics", [True, False])
def test_the_crash_comes_so_many_seconds_later_and_its_panic_is_waited_for(tmp_path, panics, monkeypatch):
    monkeypatch.setattr(moments, "PATIENCE", 0.5)
    (tmp_path / "worker.txt").write_text(WAITED)
    (tmp_path / "console.txt").write_text(ORDERED)
    begun = (tmp_path / "console.txt").stat().st_size
    os.mkfifo(tmp_path / "go")

    def crashes():
        with open(tmp_path / "go") as go:
            assert go.readline() == "\n"
        if panics:
            with (tmp_path / "console.txt").open("a") as out:
                out.write(ORDERED)

    reader = threading.Thread(target=crashes)
    reader.start()
    assert moments.late(tmp_path / "worker.txt", MACHINE, 5, 0.3, tmp_path / "late.jsonl", (tmp_path, begun, tmp_path / "go")) == (0 if panics else 3)
    reader.join()
    seen, ordered, last = map(json.loads, (tmp_path / "late.jsonl").read_text().splitlines())
    # The wait goes by another clock of this computer than the times in the file, and the two run a little unlike.
    assert ordered["ns"] - seen["ns"] >= 0.25e9 and seen["after"] == 0.3 and ordered["ordered"] == "sysrq"
    assert last["panic"] == "sysrq triggered crash" if panics else last["end"] == "no panic"


def test_the_error_comes_when_the_storage_server_has_started_and_at_the_processor_that_runs(tmp_path):
    console, heard = tmp_path / "console.txt", []
    console.write_text(STORAGE + "old\n")  # of an earlier Linux: what stood there before does not count
    begun = console.stat().st_size

    class Qemu:
        def __init__(self, folder):
            assert folder == tmp_path

        def order(self, command, **arguments):
            heard.append((command, arguments, console.read_text()))
            with console.open("a") as out:
                out.write(BROKEN.replace("\n", "\r\n"))
            return ""

    def writes():
        for part in (ORDERED, STOPPED[:20], STOPPED[20:], STORAGE[:-1], "\n"):
            with console.open("a") as out:
                out.write(part)
                out.flush()
            threading.Event().wait(0.05)

    writer = threading.Thread(target=writes)
    writer.start()
    assert moments.second(tmp_path, begun, 5, 0.1, tmp_path / "second.jsonl", qemu=Qemu) == 0
    writer.join()
    (command, arguments, before), = heard
    assert command == "human-monitor-command" and arguments == {"command-line": "mce 2 1 0xb200000000000000 0x7 0x0 0x0"} and before.endswith(STORAGE)
    seen, ordered, panic = map(json.loads, (tmp_path / "second.jsonl").read_text().splitlines())
    assert seen["ns"] + 0.08e9 <= ordered["ns"] <= panic["ns"] and ordered["ordered"] == 2 and panic["panic"] == "Fatal local machine check"


def test_a_comeback_that_never_says_the_word_is_not_crashed(tmp_path):
    (tmp_path / "console.txt").write_text(ORDERED + STOPPED)
    nothing = type("Q", (), {"order": None})()
    assert moments.second(tmp_path, 0, 0.2, 0, tmp_path / "second.jsonl", qemu=lambda folder: nothing) == 1
    # And one in which the machine ran again before the order is not crashed either.
    (tmp_path / "console.txt").write_text(ORDERED + STOPPED + STORAGE + ON)
    assert moments.second(tmp_path, 0, 5, 0.1, tmp_path / "second.jsonl", qemu=lambda folder: nothing) == 1
    assert "ran again" in (tmp_path / "second.jsonl").read_text()


def test_qemu_is_asked_in_its_own_words(tmp_path):
    heard = []

    def answers(door):
        with door.accept()[0] as s, s.makefile("rw") as f:
            f.write('{"QMP": {}}\n')
            f.flush()
            for line in f:
                heard.append(json.loads(line))
                f.write('{"event": "X"}\n{"return": {}}\n')
                f.flush()

    with socket.socket(socket.AF_UNIX) as door:
        door.bind(str(tmp_path / "qmp"))
        door.listen()
        threading.Thread(target=answers, args=(door,), daemon=True).start()
        moments.hold(tmp_path, 800000)
    assert heard[1]["execute"] == "block_set_io_throttle" and heard[1]["arguments"] == {
        "device": "virtio0", "bps": 0, "bps_rd": 800000, "bps_wr": 0, "iops": 0, "iops_rd": 0, "iops_wr": 0}


def test_the_program_in_the_machine_writes_down_each_start_and_each_question(tmp_path):
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    program = (HERE / "moments_guest.py").read_text()
    for old, new in (('("0.0.0.0", 8080)', f'("127.0.0.1", {port})'), ('"/asked"', repr(str(tmp_path / "asked"))), ('"/begun"', repr(str(tmp_path / "begun"))),
                     ('"/dev/kmsg"', repr(str(tmp_path / "kmsg")))):
        assert old in program
        program = program.replace(old, new)
    # A file ends where the kernel's log says that there is nothing more yet, as an empty pipe does.
    program = program.replace("os.read(log, 8192)", "(os.read(log, 8192) or os.read(nothing, 1))").replace("def init_said():", "nothing = os.pipe2(os.O_NONBLOCK)[0]\n\n\ndef init_said():")
    (tmp_path / "kmsg").write_text(RUNS + "\n")

    def ask(name, value, *more):
        code = subprocess.run([sys.executable, "-I", HERE / "plain.py", "ask", "127.0.0.1", str(port), "10", tmp_path / name, value, *more], timeout=60).returncode
        return code, [json.loads(x) for x in (tmp_path / name).read_text().splitlines()]

    one = subprocess.Popen([sys.executable, "-I", "-c", program])
    try:
        code, said = ask("start.jsonl", VALUE, "--again")
        first = moments.answered(said)
        assert code == 0 and first["disk"] == 0 and first["proof"] is None and len(first["begun"]) == 1 and first["init"] == [RUNS]
        caller = subprocess.Popen([sys.executable, "-I", HERE / "plain.py", "ask", "127.0.0.1", str(port), "2", tmp_path / "caller.jsonl", VALUE])
        assert caller.wait(30) == 0
        old = [json.loads(x) for x in (tmp_path / "caller.jsonl").read_text().splitlines()]
        sure = [x["answer"]["q"] for x in old if "answer" in x]
        assert len(sure) > 10 and "begun" not in old[1]["answer"] and moments.plain.unlike(old, VALUE) == ""
        # A second one in the same machine has its line on the disk, and then it finds the port taken.
        two = subprocess.run([sys.executable, "-I", "-c", program], capture_output=True, text=True, timeout=30)
        assert two.returncode == 1 and "in use" in two.stderr
        assert len(moments.answered(ask("after.jsonl", VALUE, "--again")[1])["begun"]) == 2
    finally:
        one.kill()
        one.wait()
    three = subprocess.Popen([sys.executable, "-I", "-c", program])
    try:
        last = moments.answered(ask("end.jsonl", VALUE, "--again")[1])
        assert last["disk"] == sure[-1] and len(last["begun"]) == 3 and last["proof"] is None
    finally:
        three.kill()
        three.wait()


SERVER = """#!/usr/bin/env bash
case $1 in
  console) if [ "$3" = --size ]; then stat -c %s "$AT/console.txt"; else tail -c "+$(($4 + 1))" "$AT/console.txt"; fi ;;
  show) printf 'address=127.0.0.1\\nfolder=%s\\n' "$AT" ;;
  ssh) shift 2
    case $* in
      *sysrq-trigger*) echo ready; read -r _ && { cat "$AT/crash.txt" >> "$AT/console.txt"; bash "$AT/crashed"; } ;; # and never the real one
      *boot_id*) cat "$AT/boot" ;;
      *) exec bash -c "$*" ;;
    esac ;;
  session) shift 2; AYW_SESSION=1 exec "$@" ;;
  crash) echo asked_ns=$(python3 -I -c 'import time; print(time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW))'); cat "$AT/crash.txt" >> "$AT/console.txt"; bash "$AT/crashed" ;;
esac
"""
VX = """#!/usr/bin/env bash
case "$1 $2" in
  "network create") echo '{"id": "net"}' ;;
  "machine create") setsid python3 -I -c "$(cat "$AT/program.py")" > "$AT/said" 2>&1 < /dev/null & echo $! >> "$AT/programs"; echo '{"id": "%s"}' ;;
  "machine get") echo '{"phase": "running"}' ;;
  "machine logs") cat "$AT/said"; exec sleep 5 ;;
  "port allocate") echo '{"port": '"$PORT"'}' ;;
  "version ") echo 'vx 0.1.19' ;;
esac
""" % MACHINE


@pytest.mark.parametrize("kind", ["start", "back"])
def test_a_whole_round_without_a_server(tmp_path, kind):
    """moments.sh from its first line to its last. The server, virtax and QEMU are played by what stands above."""
    at, tree, tools = tmp_path / "at", tmp_path / "tree", tmp_path / "tools"
    for folder in (at, tree / "rounds", tree / "qemu", tools):
        folder.mkdir(parents=True)
    for name in ("moments.sh", "moments.py", "moments_guest.py", "plain.py", "deaf.py"):
        shutil.copy(HERE / name, tree / "rounds")
    shutil.copy(HERE.parent / "qemu/common.sh", tree / "qemu")
    (tree / "qemu/server.sh").write_text(SERVER)
    for name in ("next.sh", "which-tree.sh"):
        (tree / "rounds" / name).write_text("echo played\n")
    for name, said in (("vx", VX), ("journalctl", '#!/bin/bash\ncase $1 in -f) cat "$AT/worker"; exec sleep ;; *) cat "$AT/worker-2" ;; esac\n'),
                       ("sleep", f'#!/bin/bash\nexec {shutil.which("sleep")} 0.2\n')):
        (tools / name).write_text(said)
        (tools / name).chmod(0o755)
    (tmp_path / "manifest.json").write_text('{"commit": "0000000000000000000000000000000000000000"}')
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    program = (HERE / "moments_guest.py").read_text().replace('("0.0.0.0", 8080)', f'("127.0.0.1", {port})').replace('"/asked"', repr(str(at / "asked"))).replace(
        '"/begun"', repr(str(at / "begun"))).replace("def init_said():", "def init_said():\n    return ['" + RUNS.replace("75847939", "1000000") + "']\n\n\ndef unused():").replace("time.clock_gettime(time.CLOCK_BOOTTIME)", "90")
    (at / "program.py").write_text(program)
    (at / "console.txt").write_text("")
    (at / "boot").write_text(BOOTS[2])
    # What the worker says after the crash is another Linux' log.
    (at / "worker").write_text(WAITED if kind == "start" else "")
    (at / "worker-2").write_text(BEGAN)
    (at / "crash.txt").write_text(ORDERED + STOPPED + STORAGE + (ON if kind == "start" else ""))
    # After the second crash the program of the machine is another start of it: it has nothing in its memory.
    anew = 'kill $(cat "$AT/programs"); sleep; ' + 'setsid python3 -I -c "$(sed "s/^boot = .*/boot = \'' + BOOTS[1] + '\'/" "$AT/program.py")" > "$AT/said" 2>&1 < /dev/null & echo $! >> "$AT/programs"\n'
    (at / "crashed").write_text(f'echo {BOOTS[3]} > "$AT/boot"\n' + (anew if kind == "back" else ""))
    asked = []

    def answers():
        while True:
            with door.accept()[0] as s, s.makefile("rw") as f:
                f.write("{}\n")
                f.flush()
                for line in f:
                    asked.append(json.loads(line))
                    if "command-line" in asked[-1]["arguments"]:
                        with (at / "console.txt").open("a") as out:
                            out.write(BROKEN)
                    f.write('{"return": {}}\n')
                    f.flush()

    with socket.socket(socket.AF_UNIX) as door:
        door.bind(str(at / "qmp"))
        door.listen()
        threading.Thread(target=answers, daemon=True).start()
        try:
            ran = subprocess.run(["bash", tree / "rounds/moments.sh", "run", "2", tmp_path / "out", kind, tmp_path], capture_output=True, text=True, timeout=120,
                                 env={**os.environ, "PATH": f"{tools}:{os.environ['PATH']}", "AT": str(at), "PORT": str(port), "AYW_UP_SECONDS": "20", "STILL": "0"}, stdin=subprocess.DEVNULL)
        finally:
            for process in (at / "programs").read_text().split() if (at / "programs").exists() else []:
                subprocess.run(["kill", process], stderr=subprocess.DEVNULL)
    last = ran.stdout.splitlines()[-1] if ran.stdout else ""
    want = "started once 1" if kind == "start" else "started from its disk 1"
    assert want in last, ran.stdout + ran.stderr
    assert ran.returncode == (0 if kind == "start" else 1)
    held = [x["arguments"]["bps_rd"] for x in asked if x["execute"] == "block_set_io_throttle"]
    assert held == ([800000, 0] if kind == "start" else [])
    assert "broke_off" not in json.loads((tmp_path / "out/meta.json").read_text())
