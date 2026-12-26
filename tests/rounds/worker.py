#!/usr/bin/env python3
"""The parts of worker.sh. All but `check` run inside the test server and print JSON (`make` prints the machines' ids).

`machines` is four ids with commas between: `stays`, whose monitor goes on; `lost`, whose monitor is killed and which has
a file; `strict`, the same without a file and with the label recovery=strict; `plain`, without a file and a label.
In a round with a real crash `stays` and `strict` are kept, `lost` is kept and that is damaged, `plain` was not kept. In one
with restarts only, all four are healthy, and `plain` alone is not kept.
"""
import contextlib
import hashlib
import json
import os
import pathlib
import signal
import struct
import subprocess
import sys
import time

NAMES = ["stays", "lost", "strict", "plain"]
KEPT = pathlib.Path("/keep/machines")
FILES = pathlib.Path("/keep/worker" if KEPT.exists() else "/run/raised/worker")
LAST = pathlib.Path("/var/lib/virtax/raised/last.json")
SECOND = pathlib.Path("/run/raise/server.json")
BOOT = pathlib.Path("/proc/sys/kernel/random/boot_id")
WHY = "a test killed its monitor"
WHY_ALL = "a test ended this Linux in name only"
AFTER_A_CRASH = "a planned restart of this server, whose Linux crashed."
# What the module says of the kept region: its size, what is free, layers, regions, pages, whether it keeps, whether it found any.
ROOM = struct.Struct("<5Q2I")
# What is left of the kept disk as `plain` starts. A machine that starts leaves 64 MiB of it free, or is not kept.
LEFT = 60 << 20
# Before a machine's program: each start of the machine's Linux adds one line to its disk.
COUNT = """import os
with open("/starts", "a") as starts:
    starts.write(open("/proc/sys/kernel/random/boot_id").read())
    starts.flush()
    os.fsync(starts.fileno())
"""


def run(*words, seconds=60):
    done = subprocess.run(words, capture_output=True, text=True, timeout=seconds)
    return done.returncode, done.stdout.strip(), done.stderr.strip()


def vx(*words, seconds=60):
    code, out, err = run("vx", *words, seconds=seconds)
    if code:
        raise SystemExit(f"vx {' '.join(words)[:200]}: exit {code}: {out} {err}")
    return out


def get(what, which):
    """What virtax shows of it, without the settings that its image brings: they are the same each time."""
    got = json.loads(vx(what, "get", which, "--json"))
    got.get("inside", {}).pop("env", None)
    return got


def monitors():
    """Each running monitor, with the names of the cards that it holds."""
    found = {}
    for folder in pathlib.Path("/proc").glob("[0-9]*"):
        try:
            words = (folder / "cmdline").read_bytes().split(b"\0")
            if not words[0].endswith(b"/virtax-vmm"):
                continue
            cards = [line.split()[1] for info in (folder / "fdinfo").iterdir() for line in info.read_text().splitlines()
                     if line.startswith("iff:") and len(line.split()) > 1]
            began = int((folder / "stat").read_text().rsplit(")", 1)[1].split()[19])
            orders = words[words.index(b"--orders") + 1].decode()
            found[int(folder.name)] = {"cards": cards, "began": began, "orders": orders}
        except (FileNotFoundError, ProcessLookupError):
            continue
    return found


def of(machine, running):
    held = json.loads(pathlib.Path("/var/lib/virtax/worker/held.json").read_text())
    cards = set(held.get(machine, {}).get("taps", []))
    return [dict(pid=pid, **one) for pid, one in running.items() if cards & set(one["cards"])]


def service(unit):
    """Which run of a service this is, and whether it runs."""
    code, out, err = run("systemctl", "show", "--property=InvocationID,ActiveState", unit)
    if code:
        raise SystemExit(f"systemctl show {unit}: exit {code}: {err}")
    return dict(line.split("=", 1) for line in out.splitlines())


def inside(machine):
    """Asks the machine itself, through virtax: which start of its Linux it is, whether its disk takes a write, and how
    often it was started from this disk."""
    line = "cat /proc/sys/kernel/random/boot_id && date +%s%N > /written && sync && cat /written && nproc && wc -l < /starts"
    try:
        code, out, err = run("vx", "machine", "exec", machine, "--no-terminal", "--", "sh", "-c", line, seconds=30)
    except subprocess.TimeoutExpired:
        return {"code": None, "out": [], "err": "no answer in 30 s"}
    return {"code": code, "out": out.split(), "err": err}


def room():
    """How much the kept region has for pages, and how much of that is free, in bytes; nothing on a server whose module keeps nothing."""
    import fcntl  # not there on every computer that only counts a round again

    try:
        with open("/dev/virtax-control", "rb", buffering=0) as control:
            _, free, *_, pages, keeps, _ = ROOM.unpack(fcntl.ioctl(control, 3 << 30 | ROOM.size << 16 | ord("x") << 8 | 17, bytes(ROOM.size)))
    except OSError as error:
        return {"error": str(error)}
    return {"pages": pages, "free": free} if keeps else {}


def second():
    """What the worker is told of the next second Linux, if somebody has looked since this Linux started."""
    try:
        told = json.loads(SECOND.read_text())
    except FileNotFoundError:
        return None
    return {"lacks": told["lacks"], "restart": told["restart"]} if told["boot"] == BOOT.read_text().strip() else None


def look(machines):
    told, running, seen = second(), monitors(), {}
    for name, machine in zip(NAMES, machines):
        got = get("machine", machine)
        seen[name] = {"get": got, "monitors": of(machine, running)}
        if seen[name]["monitors"]:
            seen[name]["inside"] = inside(machine)
    return {"at": time.time(), "boot": BOOT.read_text().strip(), "machines": seen, "monitors": running, "room": room(),
            "worker": service("virtax-worker"), "files": sorted(p.name for p in FILES.iterdir()), "second": [told, second()]}


def until(what, true, seconds):
    began = time.monotonic()
    while not true():
        if time.monotonic() - began > seconds:
            return {what: None}
        time.sleep(0.25)
    return {what: round(time.monotonic() - began, 1)}


def waiting(machine):
    return get("machine", machine).get("waiting") or ""


@contextlib.contextmanager
def no_room(there):
    """Leaves so little of the kept disk free that a machine that starts now runs without being kept, and says why."""
    if not there:
        yield
        return
    ballast = KEPT.parent / "ballast"
    seen = os.statvfs(KEPT)
    try:
        with ballast.open("wb") as file:
            os.posix_fallocate(file.fileno(), 0, seen.f_bavail * seen.f_frsize - LEFT)
        yield
    finally:
        ballast.unlink(missing_ok=True)


def make(kept=False):
    net = json.loads(vx("network", "create", "--name", "worker", "--json"))["id"]
    source, program = open("/root/python.disk").read().strip(), COUNT + open("/run/plain_guest.py").read()
    made = []
    for name in NAMES:
        disk = json.loads(vx("disk", "copy", source, "--name", name, "--json"))["id"]
        vx("disk", "wait", disk, seconds=120)
        label = ["--label", "recovery=strict"] if kept and name == "strict" else []
        # The kept region has 2 GiB, a part of them for its own lists. All four fit in it together.
        memory = "448M" if kept else "512M"
        with no_room(kept and name == "plain"):
            made.append(json.loads(vx("machine", "create", disk, "--name", name, "--cpus", "2", "--memory", memory, *label, "--net",
                                      f"eth0={net}", "--wait", "--json", "--", "python", "-I", "-c", program, seconds=180))["id"])
    if not kept:
        # Only now: a machine with this label is not started on a server that cannot protect it, and this one cannot.
        vx("machine", "update", made[NAMES.index("strict")], "--label", "recovery=strict")
    return ",".join(made)


def protected(machines):
    """Waits until what each machine shows of its protection is what this round needs."""
    said = {}
    for name, machine in zip(NAMES, machines):
        wants = name != "plain"
        said |= until(name, lambda m=machine, w=wants: ("not protected" in waiting(m)) != w, 60)
    return said


def damage(machines):
    """The last thing before the crash: one record of `lost` does not read any more."""
    record = KEPT / machines[NAMES.index("lost")] / "serial"
    with record.open("r+b") as file:
        file.write(b"damaged!")
    return {"at": time.time(), "record": "serial"}


def back(machines):
    """Waits for the worker under the second Linux to have a word for each machine."""
    stays, lost, strict, plain = machines
    return {"boot": BOOT.read_text().strip(),
            **until("stays", lambda: not (FILES / f"{stays}.json").exists() and run("systemctl", "is-active", "virtax-worker")[0] == 0, 120),
            **until("strict", lambda: not (FILES / f"{strict}.json").exists(), 60),
            **until("lost_says_so", lambda: "did not come back" in waiting(lost), 60),
            **until("plain_says_so", lambda: "started again from its disks" in waiting(plain), 120),
            **until("plain_answers", lambda: inside(plain)["code"] == 0, 60)}


def end(machines):
    old, new = BOOT.read_text().strip(), run("uuidgen", "-r")[1]
    running = monitors()
    ending = {name: of(machine, running) for name, machine in zip(NAMES, machines) if name != "stays"}
    if any(len(one) != 1 for one in ending.values()):
        raise SystemExit(f"a machine without exactly one monitor: {ending}")
    pids = {one["pid"] for [one] in ending.values()}
    before = service("virtax-worker")
    run("systemctl", "kill", "--kill-whom=main", "--signal=KILL", "virtax-worker")
    run("systemctl", "stop", "virtax-worker")
    for pid in pids:
        os.kill(pid, signal.SIGKILL)
    gone = until("ended", lambda: not pids & set(monitors()), 20)
    pathlib.Path("/run/raised/boot_id").write_text(new + "\n")
    run("mount", "--bind", "/run/raised/boot_id", str(BOOT))
    for name, why in [("stays", None), ("lost", WHY)]:
        machine = machines[NAMES.index(name)]
        (FILES / f"{machine}.json").write_text(json.dumps({
            "machine": machine, "mode": "keep", "from": old, "boot": BOOT.read_text().strip(), "owner": None,
            "until": "stop", "why": why, "socket": None}))
    LAST.write_text(json.dumps({"boot": old, "utc": int(time.time()), "why": WHY_ALL}))
    code, _, err = run("systemctl", "start", "virtax-worker", seconds=90)
    stays, lost, strict, plain = machines
    return {"from": old, "boot": new, **gone, "worker": code, "err": err,
            "services": {"virtax-worker": [before, service("virtax-worker")]},
            **until("taken_back", lambda: not (FILES / f"{stays}.json").exists(), 90),
            **until("lost_says_so", lambda: WHY in waiting(lost), 60),
            **until("strict_says_so", lambda: WHY_ALL in waiting(strict), 60),
            **until("plain_says_so", lambda: WHY_ALL in waiting(plain) and get("machine", plain)["phase"] == "running", 60),
            # virtax calls a machine running as soon as its processors run. Its disk is mounted a moment later.
            **until("plain_answers", lambda: inside(plain)["code"] == 0, 60)}


def again(_, units=("virtax-control", "virtax-worker")):
    said, services = {}, {}
    for unit in units:
        before = service(unit)
        said[unit] = run("systemctl", "restart", unit, seconds=90)[0]
        services[unit] = [before]
    time.sleep(20)  # four looks of the worker
    for unit, seen in services.items():
        seen.append(service(unit))
    return {"restarted": said, "services": services}


def restart(_):
    return again(_, ["virtax-worker"])


def captured(machine):
    point = json.loads(vx("machine", "capture", machine, "--name", "afterwards", "--json", seconds=120))["id"]
    vx("point", "wait", point, seconds=180)
    return get("point", point)


def use(machines):
    stays, lost, strict, _ = machines
    said = {"point": captured(stays)}
    for machine in (lost, strict):
        vx("machine", "stop", machine, "--force")
    said |= until("lost_is_free", lambda: get("machine", lost)["phase"] == "stopped" and not (FILES / f"{lost}.json").exists(), 60)
    said |= until("strict_is_free", lambda: get("machine", strict)["phase"] == "stopped", 60)
    vx("machine", "start", lost, "--wait", seconds=120)
    vx("machine", "start", strict)
    said |= until("strict_is_refused", lambda: "without protection" in waiting(strict), 60)
    return said


def use_kept(machines):
    stays, lost, *_ = machines
    said = {"point": captured(stays)}
    vx("machine", "stop", lost, "--force")
    said |= until("lost_is_free", lambda: get("machine", lost)["phase"] == "stopped" and not (FILES / f"{lost}.json").exists(), 60)
    vx("machine", "start", lost, "--wait", seconds=120)
    return said | until("lost_answers", lambda: inside(lost)["code"] == 0, 60)


class Points:
    """Says each point that a round has to show, and counts those that are not so."""

    def __init__(self):
        self.wrong = 0

    def __call__(self, true, what):
        print(f"  {'yes' if true else 'NO '} {what}")
        self.wrong += not true


def guest(seen, name):
    return (seen["machines"][name].get("inside", {}).get("out") or [None])[0]


def starts(seen, name):
    """How often the machine's Linux was started from its disk, by the lines on that disk."""
    out = seen["machines"][name].get("inside", {}).get("out") or []
    return int(out[3]) if len(out) == 4 else None


def pids(seen, name):
    return [(one["pid"], one["began"]) for one in seen["machines"][name]["monitors"]]


def says(seen, name):
    return seen["machines"][name]["get"].get("waiting") or ""


def after_a_crash(seen, name):
    """A machine that came back waits for nothing. While its server is not ready for another crash the machine says so, and when
    only a restart of the server ends that, it says this first. A server can get ready during a look, so either answer is right."""
    said = says(seen, name)

    def fits(told):
        if told and not told["lacks"]:
            return said == ""
        if told and told["restart"]:
            return said.startswith(AFTER_A_CRASH) and "not protected: " in said
        return said.startswith("not protected: ")
    return any(map(fits, seen["second"]))


def new_run(services, unit):
    old, new = services[unit]
    return new["ActiveState"] == "active" and "" != old["InvocationID"] != new["InvocationID"] != ""


def same_worker(want, before, looks):
    for name, seen in looks.items():
        on = {one: seen["machines"][one]["get"].get("on") for one in NAMES}
        want(None not in on.values() and on == {one: before["machines"][one]["get"].get("on") for one in NAMES},
             f"{name}: each is on the worker that it was on: {sorted(set(map(str, on.values())))}")


def once_more(want, restarted):
    for unit in ["virtax-control", "virtax-worker"]:
        want(restarted["restarted"][unit] == 0 and new_run(restarted["services"], unit),
             f"later {unit} was started once more, and it is another run of the service")


def answered(want, folder, meta, linux, steps, caller="caller"):
    """One connection to a machine all the time, and each answer from the Linux that ran in it. When each answer came."""
    lines = [json.loads(line) for line in (folder / f"{caller}.jsonl").read_text().splitlines()]
    answers = [line["answer"] for line in lines if "answer" in line]
    counts = [answer["count"] for answer in answers]
    # The round itself ends the caller, whose last line then says so. Any other end is that of the connection.
    ends = [(at, line["end"]) for at, line in enumerate(lines, 1) if "end" in line]
    want(len(answers) > 500 and ends == [(len(lines), "time is over")] and counts == list(range(counts[0], counts[0] + len(counts))),
         f"one TCP connection was open all the time: {len(answers)} answers, none missing")
    others = {answer["boot"] for answer in answers} - {linux}
    want(answers and not others, f"every answer came from the Linux that ran in it before: {len(others)} others")
    times = [line["ns"] for line in lines if "answer" in line]
    for step, (began, over) in steps.items():
        within = [time for time in times if began < time < over]
        want(within and times[0] < began < over < times[-1], f"{len(within)} of the answers came during the step {step!r}")
    pauses = [later - earlier for earlier, later in zip(times, times[1:])]
    print(f"      (the longest time between two answers was {max(pauses, default=0) / 1e6:.0f} ms)")
    right = sum(hashlib.sha256(f"{meta['value']} {answer['q']}".encode()).hexdigest() == answer["proof"] for answer in answers)
    want(right == len(answers) > 0, f"the value that is only in its memory was right in {right} of {len(answers)} answers")
    return times


def ready(point):
    return bool(point.get("id")) and point.get("ready") is True and not point.get("failed")


def read(folder, *names):
    return [json.loads((folder / f"{name}.json").read_text()) for name in names]


def times_of(folder, *names):
    steps = {name: (int(began), int(over)) for name, began, over in (
        line.split() for line in (folder / "steps.txt").read_text().splitlines())}
    if set(steps) != set(names):
        raise ValueError(f"steps.txt has only {sorted(steps)}")
    return steps


def all_fit(seen):
    """Several machines may be promised more memory than the kept region has. One that then touches a page too many is ended,
    although it was called protected. That is known, and a round in which it can happen says nothing of a comeback."""
    promised, pages = sum(one["get"]["shape"]["memory"] for one in seen["machines"].values()), seen["room"].get("pages", 0)
    if promised > pages:
        raise ValueError(f"the machines may use {promised >> 20} MiB, and the kept region has {pages >> 20} MiB for them")


def judge_restarts(folder, meta):
    """Whether four healthy machines ran on as if nothing had been while their worker was started again, each time."""
    [protection, before] = read(folder, "protected", "before")
    count = meta["restarts"]
    names = [str(at) for at in range(1, count + 1)]
    steps = times_of(folder, *(f"restart-{at}" for at in names))
    restarted = dict(zip(names, read(folder, *(f"restart-{at}" for at in names))))
    looks = {f"after-{at}": seen for at, seen in zip(names, read(folder, *(f"after-{at}" for at in names)))}
    want = Points()

    all_fit(before)
    print(f"{folder.name}: tree {meta['tree']}. Not a crash: the worker was started again {count} times.")
    want(count >= 3, f"that is at least three times: {count}")
    want(all(guest(before, name) for name in NAMES), "before: all four machines answer")
    want([starts(before, name) for name in NAMES] == [1] * 4, "before: each was started once")
    want(all(protection[name] is not None for name in NAMES), "before: each said whether it is protected")
    ran = before["worker"]["InvocationID"]
    for at in names:
        old, new = restarted[at]["services"]["virtax-worker"]
        want(restarted[at]["restarted"] == {"virtax-worker": 0} and new_run(restarted[at]["services"], "virtax-worker")
             and old["InvocationID"] == ran and looks[f"after-{at}"]["worker"] == new,
             f"restart {at}: the worker is another run of the service, and the same one is there at the look after it")
        ran = new["InvocationID"]
    want({seen["boot"] for seen in looks.values()} == {before["boot"]}, "the server's Linux is the same all the time")
    same_worker(want, before, looks)
    want(not any(seen["files"] for seen in [before, *looks.values()]), "no file says of a machine that it did not come back")
    for name in NAMES:
        print(f"  {name}, which is {'not kept, for want of room' if name == 'plain' else 'kept'}")
        for at, seen in {"before": before, **looks}.items():
            one = seen["machines"][name]
            want(len(pids(seen, name)) == 1 and pids(seen, name) == pids(before, name) and one["get"]["phase"] == "running",
                 f"{at}: it runs, in the same monitor {pids(seen, name)}")
            want("not protected" in says(seen, name) if name == "plain" else not says(seen, name),
                 f"{at}: it says of itself: {says(seen, name)!r}")
            want(guest(seen, name) == guest(before, name) and one["inside"]["code"] == 0 and starts(seen, name) == 1,
                 f"{at}: exec works, the machine's own Linux is the same, its disk takes a write and was started from once")
        answered(want, folder, meta, guest(before, name), steps, f"caller-{name}")
    print(f"{folder.name}: {want.wrong} of the points above are not as they have to be. Load of the computer at the end: {meta['load']}")
    return 1 if want.wrong else 0


def judge_crash(folder, meta):
    """What the worker made of four machines after a real crash."""
    protection, before, came, after, restarted, afterwards, used, last = read(
        folder, "protected", "before", "back", "after", "again", "after-again", "use", "at-the-end")
    steps = times_of(folder, "again", "use")
    looks = {"after": after, "after-again": afterwards, "at-the-end": last}
    crash = dict(line.split("=", 1) for line in (folder / "crash.txt").read_text().splitlines() if "=" in line)
    want = Points()

    all_fit(before)
    print(f"{folder.name}: tree {meta['tree']}. A real crash: {crash['panic']}")
    want(all(guest(before, name) for name in NAMES), "before: all four machines answer")
    want([starts(before, name) for name in NAMES] == [1] * 4, "before: each was started once")
    want(all(protection[name] is not None for name in NAMES) and not any("not protected" in says(before, name) for name in NAMES[:3]),
         "before: stays, lost and strict are protected")
    want("not protected" in says(before, "plain"), f"before: plain is not, and says so: {says(before, 'plain')!r}")
    if meta.get("after_restarts"):
        [earlier] = read(folder, "restarted")
        want(earlier["worker"] == before["worker"] and earlier["boot"] == before["boot"]
             and all(pids(earlier, name) == pids(before, name) != [] for name in NAMES),
             f"before: machines and worker are those of {meta['after_restarts']}, after its last restart")
    want(before["boot"] == crash["boot_before"] != after["boot"] == afterwards["boot"] == last["boot"],
         "another Linux runs on the server since the crash, and the same one until the end")
    once_more(want, restarted)
    same_worker(want, before, looks)
    pages, free = (before["room"].get(what, 0) for what in ["pages", "free"])
    want(0 < free < pages, f"before: the kept region was in use and not full: {free >> 20} MiB of {pages >> 20} MiB were free")
    called = [name for name in NAMES if "not protected" not in says(before, name)]
    want(called and all(guest(after, name) == guest(before, name) for name in called if name != "lost"),
         f"each machine that was called protected came back, but for the damaged one: {called}")

    for name in ["stays", "strict"]:
        print(f"  {name}, which was kept (its file was taken away after {came[name]} s)")
        want(came[name] is not None, "the worker took it back")
        for at, seen in looks.items():
            one = seen["machines"][name]
            want(len(pids(seen, name)) == 1 and pids(seen, name) == pids(after, name) and one["get"]["phase"] == "running",
                 f"{at}: it runs, in one monitor {pids(seen, name)}")
            want(after_a_crash(seen, name), f"{at}: it says whether another crash would end it, and nothing else: {says(seen, name)!r}")
            want(guest(seen, name) == guest(before, name) and one["inside"]["code"] == 0,
                 f"{at}: exec works, the machine's own Linux is the same, its disk takes a write")
            want(starts(seen, name) == 1, f"{at}: nothing else was started from its disk: {starts(seen, name)} start")
        if name == "stays":
            times = answered(want, folder, meta, guest(before, name), steps)
            # The old Linux answers for a moment after its last word. An answer counts from two seconds after it.
            late = [time for time in times if time > int(crash["asked_ns"]) + 2_000_000_000]
            want(len(late) > 100, f"{len(late)} of the answers came later than 2 s after the crash was asked for")
            want(ready(used["point"]), f"a point of it was made and is ready: {used['point'].get('id')}")

    print("  lost, which was kept, and a record of it was damaged")
    for at in ["after", "after-again"]:
        want(not pids(looks[at], "lost") and "did not come back" in says(looks[at], "lost"), f"{at}: it is not started: {says(looks[at], 'lost')!r}")
    want(used["lost_is_free"] is not None and guest(last, "lost") not in (None, guest(before, "lost")),
         "a person stopped and started it: it runs from its disks")
    want(starts(last, "lost") == 2, f"that was its second start: {starts(last, 'lost')}")

    print("  plain, which was not kept")
    for at, seen in looks.items():
        want(guest(seen, "plain") not in (None, guest(before, "plain")) and "started again from its disks" in says(seen, "plain"),
             f"{at}: it was started again from its disks and says so: {says(seen, 'plain')!r}")
    want([starts(seen, "plain") for seen in looks.values()] == [2] * 3 and guest(after, "plain") == guest(last, "plain"),
         "it was started again once")
    print(f"{folder.name}: {want.wrong} of the points above are not as they have to be. Load of the computer at the end: {meta['load']}")
    return 1 if want.wrong else 0


def check(folder):
    """0 all is as it has to be, 1 it is not, 2 the round is not complete, 3 the computer under the server failed it."""
    try:
        return judge(pathlib.Path(folder))
    except (OSError, ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
        print(f"INCOMPLETE {pathlib.Path(folder).name}: what it left does not hold all that is asked: "
              f"{type(error).__name__}: {error}")
        return 2


def judge(folder):
    if (folder / "faults.txt").read_text().strip():
        print(f"INVALID {folder.name}: the server died of the computer under it")
        return 3
    if (folder / "broke_off.txt").exists():
        print(f"INCOMPLETE {folder.name}: {(folder / 'broke_off.txt').read_text().strip()}")
        return 2
    if "virtax-worker" not in (folder / "worker.txt").read_text():
        raise ValueError("the worker's log is not in worker.txt")
    [meta] = read(folder, "meta")
    if meta.get("restarts"):
        return judge_restarts(folder, meta)
    return judge_crash(folder, meta) if meta.get("crash") else judge_name_only(folder, meta)


def judge_name_only(folder, meta):
    """What the worker made of four machines when only the name of its Linux had changed."""
    before, ended, after, restarted, afterwards, used, last = read(
        folder, "before", "end", "after", "again", "after-again", "use", "at-the-end")
    steps = times_of(folder, "end", "again", "use")
    looks = {"after": after, "after-again": afterwards, "at-the-end": last}
    want = Points()

    print(f"{folder.name}: tree {meta['tree']}. Not a crash: the server's Linux went on, only its name for the worker changed.")
    want(all(guest(before, name) for name in NAMES), "before: all four machines answer")
    want(all("not protected" in says(before, name) for name in NAMES),
         f"before: each says that it is not protected: {says(before, 'stays')!r}")
    want([starts(before, name) for name in NAMES] == [1] * 4, "before: each was started once")
    want(before["boot"] != after["boot"] == ended["boot"], "the worker started under another boot id than it ran in before")
    want(ended["worker"] == 0 and new_run(ended["services"], "virtax-worker"), "it was started, and it is another run of the service")
    once_more(want, restarted)
    same_worker(want, before, looks)

    print(f"  stays, whose monitor went on (its file was taken away after {ended['taken_back']} s)")
    want(ended["taken_back"] is not None, "the worker took it back")
    for name, seen in looks.items():
        same = pids(seen, "stays") == pids(before, "stays") and len(pids(seen, "stays")) == 1
        want(same and seen["machines"]["stays"]["get"]["phase"] == "running", f"{name}: it runs, in the same monitor {pids(seen, 'stays')}")
        want(guest(seen, "stays") == guest(before, "stays") and seen["machines"]["stays"]["inside"]["code"] == 0,
             f"{name}: exec works, the machine's own Linux is the same, its disk takes a write")
        want(starts(seen, "stays") == 1, f"{name}: nothing else was started from its disk: {starts(seen, 'stays')} start")
    answered(want, folder, meta, guest(before, "stays"), steps)
    want(ready(used["point"]), f"a point of it was made and is ready: {used['point'].get('id')}")

    print("  lost, whose monitor was killed, with a file")
    for name in ["after", "after-again"]:
        want(not pids(looks[name], "lost") and WHY in says(looks[name], "lost"), f"{name}: it is not started: {says(looks[name], 'lost')!r}")
    want(used["lost_is_free"] is not None and guest(last, "lost") not in (None, guest(before, "lost")),
         "a person stopped and started it: it runs from its disks")
    want(starts(last, "lost") == 2, f"that was its second start: {starts(last, 'lost')}")

    print("  strict, whose monitor was killed, without a file")
    for name in ["after", "after-again"]:
        want(not pids(looks[name], "strict") and WHY_ALL in says(looks[name], "strict"),
             f"{name}: it is not started: {says(looks[name], 'strict')!r}")
    want(used["strict_is_free"] is not None and used["strict_is_refused"] is not None and not pids(last, "strict"),
         f"started by a person on a server that cannot protect it, it is refused: {says(last, 'strict')!r}")

    print("  plain, whose monitor was killed, without a file and a label")
    for name, seen in looks.items():
        want(guest(seen, "plain") not in (None, guest(before, "plain")) and WHY_ALL in says(seen, "plain"),
             f"{name}: it was started again from its disks and says so: {says(seen, 'plain')!r}")
    want([starts(seen, "plain") for seen in looks.values()] == [2] * 3 and guest(after, "plain") == guest(last, "plain"),
         "it was started again once")
    print(f"{folder.name}: {want.wrong} of the points above are not as they have to be")
    return 1 if want.wrong else 0


if __name__ == "__main__":
    what, rest = sys.argv[1], sys.argv[2:]
    if what == "check":
        sys.exit(check(*rest))
    if what.startswith("make"):
        print(make(what == "make-kept"))
    else:
        parts = {"look": look, "end": end, "again": again, "use": use, "protected": protected, "damage": damage, "back": back,
                 "use-kept": use_kept, "restart": restart}
        print(json.dumps(parts[what](rest[0].split(",")), indent=1))
