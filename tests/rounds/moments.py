#!/usr/bin/env python3
"""What moments.sh does from outside of the server to crash it in one of two moments, and what its rounds show.

moments.py hold <folder of the server> <bytes>    QEMU lets the server read only so many bytes a second from its drive. 0 ends that
moments.py late <log> <machine> <seconds> <after> <file> [<folder of the server> <from byte> <pipe>]    until the worker says in that
                             log that the machine's init did not answer the order to start its program within the worker's 20 s, and
                             <after> seconds more. Then a line goes into the pipe, whose reader ends the server's Linux, and the panic
                             has to be on its console behind that byte. What was seen and when goes into the file. Exit code: 0 all of
                             it came, 1 init had answered before, 2 the worker said neither, 3 no panic came
moments.py second <folder of the server> <from byte> <seconds> <after> <file>    waits until the second Linux says on the console, behind
                             that byte, that it has started the storage server, and <after> seconds more. The machine does not run yet
                             then. QEMU reports an error that nobody can repair at the one processor on which that Linux runs, and it
                             panics. Exit code: 0 it did, 1 the line did not come or the machine ran again, 2 no panic came
moments.py check <folder>...    what the raw files of each round show, one line for each, and then their number, all together and by
                             processor. It reads nothing else
moments.py list <folder>...     the same for the computers of the workflow: a line for each one in these folders, also for one on which
                             nothing was played and for a round that left no files. The number of each is the name of its folder

A round of the kind "start" is one of these:
    started once             the machine went on after the crash, its program was started once, and at the end it answers
    started twice            the machine went on, and its program was started a second time in it
    did not go on            the machine did not go on, or it went on and gives no answer at the end
A round of the kind "back":
    went on                  the machine and its memory were there after the second crash
    started from its disk    it was started again from its disk, without help, and all that it had confirmed was there
    lost a write             it was started again, and a question that it had confirmed is not on its disk
    did not come back        no new connection was answered
And each kind can have these, which are no verdict:
    not hit                  the crash did not come in the moment that the round is about
    no verdict               the files are not whole, the round broke off, or the server died of the computer under it

Exit code: 0 the machine went on in each round and its program was started once, 1 not, 2 one has no verdict. The highest one is given.
"""
import collections
import hashlib
import json
import pathlib
import re
import socket
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
import plain  # noqa: E402

# QEMU's order for an error of the processor: valid, not repaired, reported, and the state of the processor is damaged (as died.py has
# it for its way "hardware"). It comes from outside, so it reaches a Linux that takes no login yet.
ERROR = "mce {} 1 0xb200000000000000 0x7 0x0 0x0"
CRASHED = re.compile(rb"raise-first: all \d+ processors of the dead Linux stopped, [^\n]*; processor (\d+) had crashed\r?\n")
MOMENT = re.compile(rb"raise-next: +\d+ ms the storage server is started\r?\n")
PANIC = re.compile(rb"(?<!end )Kernel panic - not syncing: ([^\r\n]*)\r?\n")
GOES_ON = re.compile(rb"raise-next: +\d+ ms machine (mch_\w+) goes on\r?\n")
ORDERED = b"sysrq triggered crash"
HARDWARE = re.compile(rb"Fatal .*machine check")
# The worker's words (virtax/worker/bin/src/inside.rs), and those of init (virtax/guest/init/src/machine.rs).
GAVE_UP, BEGAN, RUNS = "did not answer within 20s", "init began what the machine runs", "the command runs"
WORDS = {"start": {"started once": 0, "started twice": 1, "did not go on": 1},
         "back": {"went on": 0, "started from its disk": 1, "lost a write": 1, "did not come back": 1}}
NOT_HIT, NOTHING = "not hit", "no verdict"
PATIENCE = 20  # seconds that a server may take from the order to its panic


class Qemu:
    """The way to QEMU's own orders. Only one can have it at a time."""

    def __init__(self, folder):
        self.socket = socket.socket(socket.AF_UNIX)
        self.socket.settimeout(10)
        self.socket.connect(str(pathlib.Path(folder) / "qmp"))
        self.file = self.socket.makefile("rw")
        self.file.readline()
        self.order("qmp_capabilities")

    def order(self, command, **arguments):
        self.file.write(json.dumps({"execute": command, "arguments": arguments}) + "\n")
        self.file.flush()
        while "return" not in (said := json.loads(self.file.readline() or '{"error": "it ended"}')):
            if "error" in said:
                raise RuntimeError(f"QEMU: {said['error']}")
        return said["return"]


def hold(folder, most):
    limits = dict.fromkeys(("bps", "bps_rd", "bps_wr", "iops", "iops_rd", "iops_wr"), 0)
    Qemu(folder).order("block_set_io_throttle", device="virtio0", **{**limits, "bps_rd": most})


def of_the_worker(text, machine):
    """The worker's lines about the first order to this machine's init, without colours."""
    text = re.sub(r"\x1b\[[0-9;]*m", "", text)
    return [line for line in text.splitlines() if "virtax_worker::inside" in line and re.search(rf"machine=\"?{machine}\b", line)]


def writer(out):
    def put(**what):
        out.write(json.dumps({"ns": plain.now(), "utc": time.time(), **what}) + "\n")
    return put


def late(log, machine, seconds, after, path, crash=(), tick=0.05):
    end, order_at = time.monotonic() + seconds, None
    with open(path, "w", buffering=1) as out:
        put = writer(out)
        while time.monotonic() < end:
            said = of_the_worker(pathlib.Path(log).read_text(errors="replace"), machine)
            if any(BEGAN in line for line in said):
                put(end="init had answered")
                return 1
            if order_at is None and any(GAVE_UP in line for line in said):
                put(seen="init did not answer within 20 s", after=after)
                order_at = time.monotonic() + after
            if order_at is not None and time.monotonic() >= order_at:
                break
            time.sleep(tick)
        else:
            put(end="time is over")
            return 2
        if not crash:
            return 0
        folder, start, pipe = crash
        with open(pathlib.Path(folder) / "console.txt", "rb") as console, open(pipe, "w") as go:
            console.seek(start)
            put(ordered="sysrq")
            go.write("\n")
            go.flush()
            text, end = b"", time.monotonic() + PATIENCE
            while time.monotonic() < end:
                text += console.read()
                if found := PANIC.search(text):
                    put(panic=found[1].decode(errors="replace"))
                    return 0
                time.sleep(0.002)
        put(end="no panic")
        return 3


def second(folder, start, seconds, after, path, qemu=Qemu, tick=0.002):
    """0 when the second panic was seen."""
    order, end, text, ordered, order_at = qemu(folder).order, time.monotonic() + seconds, b"", None, None
    with open(pathlib.Path(folder) / "console.txt", "rb") as console, open(path, "w", buffering=1) as out:
        put = writer(out)
        console.seek(start)
        while time.monotonic() < end:
            new = console.read()
            text += new
            if order_at is None and MOMENT.search(text) and CRASHED.search(text):
                put(seen="the storage server is started", after=after)
                order_at = time.monotonic() + after
            if order_at is None or time.monotonic() < order_at or ordered and not new:
                time.sleep(tick)
                continue
            if ordered is None:
                if GOES_ON.search(text):
                    put(end="the machine ran again before that")
                    return 1
                ordered, on = True, CRASHED.search(text)
                said = order("human-monitor-command", **{"command-line": ERROR.format(int(on[1]))})
                put(ordered=int(on[1]), said=said)
            if found := [x for x in PANIC.finditer(text) if not x[1].startswith(ORDERED)]:
                put(panic=found[0][1].decode(errors="replace"))
                return 0
        put(end="time is over")
    return 1 if ordered is None else 2


def answered(said):
    """The last answer of a caller who asks until one connection is answered, or None."""
    return said[-2]["answer"] if len(said) > 1 and said[-1].get("end") == "answered" else None


def judge_start(folder, meta, console):
    said = of_the_worker((folder / "worker.txt").read_text(errors="replace"), meta["machine"])
    if any(BEGAN in line for line in said) or not any(GAVE_UP in line for line in said):
        return NOT_HIT, "init had answered before the crash" if any(BEGAN in line for line in said) else "the worker did not wait 20 s for init before the crash"
    first, end = answered(plain.lines(folder / "after.jsonl")), answered(plain.lines(folder / "end.jsonl"))
    again = answered(plain.lines(folder / "again.jsonl")) if (folder / "again.jsonl").exists() else None
    if meta["machine"] not in {x[1].decode() for x in GOES_ON.finditer(console)}:
        return "did not go on", "the second Linux did not go on with the machine"
    last = end or again or first
    if not last:
        return "did not go on", "the second Linux went on with it, and no new connection was ever answered"
    # Each start of the program has its line on the disk. The machine that went on is the one of the first of them, if that one began
    # before the crash. It says so by its own clock, which stands still while no Linux runs it, and so does its time since its start.
    crash = next(x["utc"] for x in plain.lines(folder / "late.jsonl") if "ordered" in x) + meta["clock_ahead"]
    life, since = last["begun"][0]["boot"], last["begun"][0]["utc"] - last["begun"][0]["up"]
    if since > crash:
        return "did not go on", f"the machine that answers began {since - crash:.1f} s after the crash, so it was started again from its disk"
    starts = [x for x in last["begun"] if x["boot"] == life]
    ran = max(([float(line.split(",")[2]) / 1e6 for line in x["init"] if RUNS in line] for x in (*starts, *(x for x in (first, end) if x and x["boot"] == life))), key=len)
    when = since + ran[0] - crash
    alive = end and end["boot"] == life
    told = (f"the machine began {crash - since:.1f} s before the crash, and init started the program {abs(when):.1f} s {'before' if when < 0 else 'after'} it by the machine's "
            f"clock; {len(starts)} starts of the program are on the disk, and init's log has {len(ran)}; "
            + (f"the first answer came {(plain.lines(folder / 'after.jsonl')[-1]['ns'] - meta['crash_ns']) / 1e9:.1f} s after the crash" if first else
               "no new connection was answered after the crash")
            + ("" if alive else f"; at the end the machine gave no answer, and virtax said that it is {meta['phase']}" if not end else
               "; at the end another start of the machine answered"))
    return ("started twice" if max(len(starts), len(ran)) > 1 else "started once" if alive else "did not go on"), told


def judge_back(folder, meta, console):
    looked = {key: value for line in plain.lines(folder / "second.jsonl") for key, value in line.items()}
    moment, on, panics = MOMENT.search(console), GOES_ON.search(console), list(PANIC.finditer(console))
    if len(panics) != 2 or not panics[0][1].startswith(ORDERED) or not HARDWARE.match(panics[1][1]) or "ordered" not in looked:
        return NOT_HIT, f"the console has {len(panics)} panics, and not the ordered one and the one after it"
    if not moment or not panics[0].start() < moment.start() < panics[1].start():
        return NOT_HIT, "the second panic did not come after the storage server was started"
    if on and on.start() < panics[1].start():
        return NOT_HIT, "the machine ran again before the second panic"
    old, new = plain.lines(folder / "caller.jsonl"), plain.lines(folder / "after.jsonl")
    said, end = answered(new), old[-1].get("end")
    wrong = plain.unlike(old, meta["value"]) or said and plain.unlike(new)
    before = [x["answer"] for x in old if "answer" in x and x["ns"] < meta["crash_ns"]]
    late = [x["answer"] for x in old if "answer" in x and x["ns"] > meta["crash_ns"] + plain.SETTLED]
    if wrong or len(before) < 20 or not all(plain.right(x, meta["value"]) for x in before):
        return NOTHING, wrong or f"only {len(before)} right answers before the first crash"
    if not said:
        waited = (new[-1]["ns"] - meta["crash_ns"]) / 1e9
        return "did not come back" if waited >= meta["up_seconds"] else NOTHING, f"no new connection was answered until {waited:.0f} s after the first crash"
    # An answer that came until the dying Linux stood still is a confirmed one as well.
    sure = max(x["answer"]["q"] for x in old if "answer" in x)
    told = (f"the old connection had {len(before)} answers before the first crash and {len(late)} after it, and ended with {end}; a new one was answered "
            f"{(new[-2]['ns'] - meta['crash_ns']) / 1e9:.1f} s after the first crash, {(new[-2]['ns'] - looked_at(folder)) / 1e9:.1f} s after the second")
    same = said["boot"] == before[0]["boot"]
    if same and plain.right(said, meta["value"]):
        return "went on", told
    if same or said["proof"] is not None:
        return NOTHING, f"what the machine says afterwards does not fit together; {told}"
    told += f"; the machine had confirmed {sure} questions, and its disk had {said['disk']}"
    # The line of its first start was on the disk before any question.
    return ("started from its disk" if said["disk"] >= sure and said["begun"][0]["boot"] == before[0]["boot"] else "lost a write"), told


def looked_at(folder):
    return next(x["ns"] for x in plain.lines(folder / "second.jsonl") if "panic" in x)


def judge(folder):
    """Its kind, its word, its processor and what there is to say."""
    kind = processor = "-"
    try:
        sums = dict(reversed(line.split("  ", 1)) for line in (folder / "SHA256SUMS").read_text().splitlines())
        changed = [name for name, sum in sums.items() if hashlib.sha256((folder / name).read_bytes()).hexdigest() != sum]
        meta = json.loads((folder / "meta.json").read_text())
        kind, processor = meta["kind"], meta["processor"]
        if changed or "meta.json" not in sums:
            return kind, NOTHING, processor, f"changed since the round: {', '.join(changed)}"
        if (folder / "faults.txt").read_text().strip():
            return kind, NOTHING, processor, "the server died of the computer under it (faults.txt)"
        if "not_hit" in meta:
            return kind, NOT_HIT, processor, meta["not_hit"]
        if "broke_off" in meta:
            return kind, NOTHING, processor, f"it broke off: {meta['broke_off']}"
        # Without a login after the crash nothing is there for it, and that is no gap: whether the machine answered is asked from outside.
        if meta["server_boot_before"] == meta["server_boot_after"]:
            return kind, NOTHING, processor, "the server runs the same Linux as before"
        console = (folder / "console-1.txt").read_bytes()
        if kind == "start" and [x[1].startswith(ORDERED) for x in PANIC.finditer(console)] != [True]:
            return kind, NOTHING, processor, "its console does not have the one panic that was ordered"
        return kind, *(lambda word, said: (word, processor, said))(*{"start": judge_start, "back": judge_back}[kind](folder, meta, console))
    except (OSError, ValueError, KeyError, TypeError, IndexError, StopIteration) as error:
        return kind, NOTHING, processor, f"it cannot be read: {type(error).__name__}: {error}"


def check(folders):
    judged = []
    for folder in map(pathlib.Path, folders):
        judged.append(judge(folder))
        print(f"{'/'.join(folder.resolve().parts[-2:])} | {line(*judged[-1])}")
    print()
    return count(judged)


def line(kind, word, processor, said):
    return f"{kind} | {processor} | {word.upper()} | {said}"


def of_computers(folders):
    """What the job of each computer wrote down before its first round, and then its rounds."""
    judged, played = [], []
    for folder in sorted((x for folder in map(pathlib.Path, folders) for x in folder.iterdir() if x.is_dir()), key=lambda x: int(x.name)):
        where, processor, *why = (folder / "computer.txt").read_text().splitlines()
        run, processor = re.search(r"run (\d+)", where)[1], processor.split(", ")[0]
        why = [x.removeprefix("not played: ") for x in why if x.startswith("not played: ")]
        played.append((not why, processor))
        for kind in () if why else re.findall(r"\b(start|back|calm)\b", where):
            there = judge(folder / kind) if (folder / kind).is_dir() else (kind, NOTHING, processor, "the round left no files")
            judged.append(there)
            print(f"{folder.name} | {run} | {line(*there)}")
        if why:
            print(f"{folder.name} | {run} | - | {processor} | NOT PLAYED | {why[0]}")
    print()
    for did, processor in sorted(set(played), key=lambda x: (not x[0], x[1])):
        print(f"{played.count((did, processor))} computers, {processor}: {'played' if did else 'not played'}")
    print(f"{len(played)} computers in all\n")
    return count(judged)


def count(judged):
    rounds, worst = collections.defaultdict(collections.Counter), 0
    for kind, word, processor, _ in judged:
        rounds[kind, "all"][word] += 1
        rounds[kind, processor][word] += 1
        worst = max(worst, WORDS.get(kind, {}).get(word, 2))
    for (kind, processor), counted in sorted(rounds.items(), key=lambda x: (x[0][0], x[0][1] != "all", x[0][1])):
        words = [*WORDS.get(kind, {}), NOT_HIT, NOTHING]
        told = sum(counted[word] for word in WORDS.get(kind, {}))
        print(f"{kind}, {processor}: {sum(counted.values())} rounds, {told} with a verdict: " + ", ".join(f"{word} {counted[word]}" for word in words))
    return worst


if __name__ == "__main__":
    what, words = sys.argv[1:2], sys.argv[2:]
    if what == ["hold"] and len(words) == 2:
        hold(words[0], int(words[1]))
    elif what == ["late"] and len(words) in (5, 8):
        sys.exit(late(words[0], words[1], float(words[2]), float(words[3]), words[4], (words[5], int(words[6]), words[7]) if words[5:] else ()))
    elif what == ["second"] and len(words) == 5:
        sys.exit(second(words[0], int(words[1]), float(words[2]), float(words[3]), words[4]))
    elif what == ["check"] and words:
        sys.exit(check(words))
    elif what == ["list"] and words:
        sys.exit(of_computers(words))
    else:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
