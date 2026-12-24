#!/usr/bin/env python3
"""The parts of worker.sh. All but `check` run inside the test server and print JSON (`make` prints the machines' ids).

`machines` is four ids with commas between: `stays`, whose monitor goes on; `lost`, whose monitor is killed and which has
a file; `strict`, the same without a file and with the label recovery=strict; `plain`, without a file and a label.
"""
import hashlib
import json
import os
import pathlib
import signal
import subprocess
import sys
import time

NAMES = ["stays", "lost", "strict", "plain"]
FILES = pathlib.Path("/run/raised/worker")
LAST = pathlib.Path("/var/lib/virtax/raised/last.json")
BOOT = pathlib.Path("/proc/sys/kernel/random/boot_id")
WHY = "a test killed its monitor"
WHY_ALL = "a test ended this Linux in name only"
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


def get(machine):
    return json.loads(vx("machine", "get", machine, "--json"))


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


def look(machines):
    running, seen = monitors(), {}
    for name, machine in zip(NAMES, machines):
        got = get(machine)
        seen[name] = {"get": got, "monitors": of(machine, running)}
        if seen[name]["monitors"]:
            seen[name]["inside"] = inside(machine)
    return {"at": time.time(), "boot": BOOT.read_text().strip(), "machines": seen, "monitors": running,
            "files": sorted(p.name for p in FILES.iterdir())}


def until(what, true, seconds):
    began = time.monotonic()
    while not true():
        if time.monotonic() - began > seconds:
            return {what: None}
        time.sleep(0.25)
    return {what: round(time.monotonic() - began, 1)}


def waiting(machine):
    return get(machine).get("waiting") or ""


def make():
    net = json.loads(vx("network", "create", "--name", "worker", "--json"))["id"]
    source, program = open("/root/python.disk").read().strip(), COUNT + open("/run/plain_guest.py").read()
    made = []
    for name in NAMES:
        disk = json.loads(vx("disk", "copy", source, "--name", name, "--json"))["id"]
        vx("disk", "wait", disk, seconds=120)
        made.append(json.loads(vx("machine", "create", disk, "--name", name, "--cpus", "2", "--memory", "512M", "--net",
                                  f"eth0={net}", "--wait", "--json", "--", "python", "-I", "-c", program, seconds=180))["id"])
    # Only now: a machine with this label is not started on a server that cannot protect it, and this one cannot.
    vx("machine", "update", made[NAMES.index("strict")], "--label", "recovery=strict")
    return ",".join(made)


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
            **until("plain_says_so", lambda: WHY_ALL in waiting(plain) and get(plain)["phase"] == "running", 60),
            # virtax calls a machine running as soon as its processors run. Its disk is mounted a moment later.
            **until("plain_answers", lambda: inside(plain)["code"] == 0, 60)}


def again(_):
    said, services = {}, {}
    for unit in ["virtax-control", "virtax-worker"]:
        before = service(unit)
        said[unit] = run("systemctl", "restart", unit, seconds=90)[0]
        services[unit] = [before]
    time.sleep(20)  # four looks of the worker
    for unit, seen in services.items():
        seen.append(service(unit))
    return {"restarted": said, "services": services}


def use(machines):
    stays, lost, strict, _ = machines
    point = json.loads(vx("machine", "capture", stays, "--name", "afterwards", "--json", seconds=120))["id"]
    vx("point", "wait", point, seconds=180)
    said = {"point": json.loads(vx("point", "get", point, "--json"))}
    for machine in (lost, strict):
        vx("machine", "stop", machine, "--force")
    said |= until("lost_is_free", lambda: get(lost)["phase"] == "stopped" and not (FILES / f"{lost}.json").exists(), 60)
    said |= until("strict_is_free", lambda: get(strict)["phase"] == "stopped", 60)
    vx("machine", "start", lost, "--wait", seconds=120)
    vx("machine", "start", strict)
    said |= until("strict_is_refused", lambda: "without protection" in waiting(strict), 60)
    return said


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
    names = ["meta", "before", "end", "after", "again", "after-again", "use", "at-the-end"]
    meta, before, ended, after, restarted, afterwards, used, last = (
        json.loads((folder / f"{name}.json").read_text()) for name in names)
    steps = {name: (int(began), int(over)) for name, began, over in (
        line.split() for line in (folder / "steps.txt").read_text().splitlines())}
    if set(steps) != {"end", "again", "use"}:
        raise ValueError(f"steps.txt has only {sorted(steps)}")
    if "virtax-worker" not in (folder / "worker.txt").read_text():
        raise ValueError("the worker's log is not in worker.txt")
    looks = {"after": after, "after-again": afterwards, "at-the-end": last}
    wrong = []

    def want(true, what):
        print(f"  {'yes' if true else 'NO '} {what}")
        if not true:
            wrong.append(what)

    def guest(seen, name):
        return (seen["machines"][name].get("inside", {}).get("out") or [None])[0]

    def starts(seen, name):
        """How often the machine's Linux was started from its disk, by the lines on that disk."""
        out = seen["machines"][name].get("inside", {}).get("out") or []
        return int(out[3]) if len(out) == 4 else None

    def new_run(services, unit):
        old, new = services[unit]
        return new["ActiveState"] == "active" and "" != old["InvocationID"] != new["InvocationID"] != ""

    def pids(seen, name):
        return [(one["pid"], one["began"]) for one in seen["machines"][name]["monitors"]]

    def says(seen, name):
        return seen["machines"][name]["get"].get("waiting") or ""

    print(f"{folder.name}: tree {meta['tree']}. Not a crash: the server's Linux went on, only its name for the worker changed.")
    want(all(guest(before, name) for name in NAMES), "before: all four machines answer")
    want(all("not protected" in says(before, name) for name in NAMES),
         f"before: each says that it is not protected: {says(before, 'stays')!r}")
    want([starts(before, name) for name in NAMES] == [1] * 4, "before: each was started once")
    want(before["boot"] != after["boot"] == ended["boot"], "the worker started under another boot id than it ran in before")
    want(ended["worker"] == 0 and new_run(ended["services"], "virtax-worker"), "it was started, and it is another run of the service")
    for unit in ["virtax-control", "virtax-worker"]:
        want(restarted["restarted"][unit] == 0 and new_run(restarted["services"], unit),
             f"later {unit} was started once more, and it is another run of the service")
    for name, seen in looks.items():
        on = {one: seen["machines"][one]["get"].get("on") for one in NAMES}
        want(None not in on.values() and on == {one: before["machines"][one]["get"].get("on") for one in NAMES},
             f"{name}: each is on the worker that it was on: {sorted(set(map(str, on.values())))}")

    print(f"  stays, whose monitor went on (its file was taken away after {ended['taken_back']} s)")
    want(ended["taken_back"] is not None, "the worker took it back")
    for name, seen in looks.items():
        same = pids(seen, "stays") == pids(before, "stays") and len(pids(seen, "stays")) == 1
        want(same and seen["machines"]["stays"]["get"]["phase"] == "running", f"{name}: it runs, in the same monitor {pids(seen, 'stays')}")
        want(guest(seen, "stays") == guest(before, "stays") and seen["machines"]["stays"]["inside"]["code"] == 0,
             f"{name}: exec works, the machine's own Linux is the same, its disk takes a write")
        want(starts(seen, "stays") == 1, f"{name}: nothing else was started from its disk: {starts(seen, 'stays')} start")
    lines = [json.loads(line) for line in (folder / "caller.jsonl").read_text().splitlines()]
    answers = [line["answer"] for line in lines if "answer" in line]
    counts = [answer["count"] for answer in answers]
    # The round itself ends the caller, in the middle of a question at most.
    want(len(answers) > 500 and not any("end" in line for line in lines) and counts == list(range(counts[0], counts[0] + len(counts))),
         f"one TCP connection was open all the time: {len(answers)} answers, none missing")
    others = {answer["boot"] for answer in answers} - {guest(before, "stays")}
    want(answers and not others, f"every answer came from the Linux that ran in it before: {len(others)} others")
    times = [line["ns"] for line in lines if "answer" in line]
    for step, (began, over) in steps.items():
        within = [time for time in times if began < time < over]
        want(within and times[0] < began < over < times[-1], f"{len(within)} of the answers came during the step {step!r}")
    pauses = [later - earlier for earlier, later in zip(times, times[1:])]
    print(f"      (the longest time between two answers was {max(pauses, default=0) / 1e6:.0f} ms)")
    right = sum(hashlib.sha256(f"{meta['value']} {answer['q']}".encode()).hexdigest() == answer["proof"] for answer in answers)
    want(right == len(answers) > 0, f"the value that is only in its memory was right in {right} of {len(answers)} answers")
    want(bool(used["point"].get("id")) and used["point"].get("ready") is True and not used["point"].get("failed"),
         f"a point of it was made and is ready: {used['point'].get('id')}")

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
    print(f"{folder.name}: {len(wrong)} of the points above are not as they have to be")
    return 1 if wrong else 0


if __name__ == "__main__":
    what, rest = sys.argv[1], sys.argv[2:]
    if what == "check":
        sys.exit(check(*rest))
    if what == "make":
        print(make())
    else:
        print(json.dumps({"look": look, "end": end, "again": again, "use": use}[what](rest[0].split(",")), indent=1))
