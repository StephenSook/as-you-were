#!/usr/bin/env python3
"""The parts of worker.sh. All but `check` run inside the test server and print JSON (`make` prints the machines' ids).

`machines` is four ids with commas between: `stays`, whose monitor goes on; `lost`, whose monitor is killed and which has
a file; `strict`, the same without a file and with the label recovery=strict; `plain`, without a file and a label.
In a round with a real crash `stays` and `strict` are kept, `lost` is kept and that is damaged, `plain` was not kept.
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
KEPT = pathlib.Path("/keep/machines")
FILES = pathlib.Path("/keep/worker" if KEPT.exists() else "/run/raised/worker")
LAST = pathlib.Path("/var/lib/virtax/raised/last.json")
BOOT = pathlib.Path("/proc/sys/kernel/random/boot_id")
WHY = "a test killed its monitor"
WHY_ALL = "a test ended this Linux in name only"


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


def inside(machine):
    """Asks the machine itself, through virtax: which start of its Linux it is, and whether its disk takes a write."""
    line = "cat /proc/sys/kernel/random/boot_id && date +%s%N > /written && sync && cat /written && nproc"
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


def make(kept=False):
    net = json.loads(vx("network", "create", "--name", "worker", "--json"))["id"]
    source, program = open("/root/python.disk").read().strip(), open("/run/plain_guest.py").read()
    made = []
    for name in NAMES:
        disk = json.loads(vx("disk", "copy", source, "--name", name, "--json"))["id"]
        vx("disk", "wait", disk, seconds=120)
        label = ["--label", "recovery=strict"] if kept and name == "strict" else []
        # The kept region has 2 GiB. The last machine is larger than what is left of it.
        memory = "1G" if kept and name == "plain" else "512M"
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
            **until("taken_back", lambda: not (FILES / f"{stays}.json").exists() and run("systemctl", "is-active", "virtax-worker")[0] == 0, 120),
            **until("strict_taken_back", lambda: not (FILES / f"{strict}.json").exists(), 60),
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
            **until("taken_back", lambda: not (FILES / f"{stays}.json").exists(), 90),
            **until("lost_says_so", lambda: WHY in waiting(lost), 60),
            **until("strict_says_so", lambda: WHY_ALL in waiting(strict), 60),
            **until("plain_says_so", lambda: WHY_ALL in waiting(plain) and get(plain)["phase"] == "running", 60),
            # virtax calls a machine running as soon as its processors run. Its disk is mounted a moment later.
            **until("plain_answers", lambda: inside(plain)["code"] == 0, 60)}


def again(_):
    said = [run("systemctl", "restart", unit, seconds=90)[0] for unit in ["virtax-control", "virtax-worker"]]
    time.sleep(20)  # four looks of the worker
    return {"restarted": said}


def use(machines):
    stays, lost, strict, _ = machines
    said = {"point": json.loads(vx("machine", "capture", stays, "--name", "afterwards", "--json", seconds=120))}
    for machine in (lost, strict):
        vx("machine", "stop", machine, "--force")
    said |= until("lost_is_free", lambda: get(lost)["phase"] == "stopped" and not (FILES / f"{lost}.json").exists(), 60)
    said |= until("strict_is_free", lambda: get(strict)["phase"] == "stopped", 60)
    vx("machine", "start", lost, "--wait", seconds=120)
    vx("machine", "start", strict)
    said |= until("strict_is_refused", lambda: "without protection" in waiting(strict), 60)
    return said


def use_kept(machines):
    stays, lost, *_ = machines
    said = {"point": json.loads(vx("machine", "capture", stays, "--name", "afterwards", "--json", seconds=120))}
    vx("machine", "stop", lost, "--force")
    said |= until("lost_is_free", lambda: get(lost)["phase"] == "stopped" and not (FILES / f"{lost}.json").exists(), 60)
    vx("machine", "start", lost, "--wait", seconds=120)
    return said | until("lost_answers", lambda: inside(lost)["code"] == 0, 60)


def check_crash(folder, meta):
    """What the worker made of four machines after a real crash."""
    names = ["protected", "before", "back", "after", "after-again", "use", "at-the-end"]
    protection, before, came, after, afterwards, used, last = (json.loads((folder / f"{name}.json").read_text()) for name in names)
    looks = {"after": after, "after-again": afterwards, "at-the-end": last}
    crash = dict(line.split("=", 1) for line in (folder / "crash.txt").read_text().splitlines() if "=" in line)
    wrong = []

    def want(true, what):
        print(f"  {'yes' if true else 'NO '} {what}")
        if not true:
            wrong.append(what)

    def guest(seen, name):
        return (seen["machines"][name].get("inside", {}).get("out") or [None])[0]

    def pids(seen, name):
        return [(one["pid"], one["began"]) for one in seen["machines"][name]["monitors"]]

    def says(seen, name):
        return seen["machines"][name]["get"].get("waiting") or ""

    def runs(seen, name):
        one = seen["machines"][name]
        return len(one["monitors"]) == 1 and one["get"]["phase"] == "running" and one["inside"]["code"] == 0

    print(f"{folder.name}: tree {meta['tree']}. A real crash: {crash['panic']}")
    want(all(guest(before, name) for name in NAMES), "before: all four machines answer")
    want(all(protection[name] is not None for name in NAMES) and not any("not protected" in says(before, name) for name in NAMES[:3]),
         "before: stays, lost and strict are protected")
    want("not protected" in says(before, "plain"), f"before: plain is not, and says so: {says(before, 'plain')!r}")
    want(before["boot"] == crash["boot_before"] != after["boot"] == afterwards["boot"] == last["boot"],
         "another Linux runs on the server since the crash, and the same one until the end")

    for name in ["stays", "strict"]:
        print(f"  {name}, which was kept")
        want(came["taken_back" if name == "stays" else "strict_taken_back"] is not None, "the worker took it back")
        for at, seen in looks.items():
            want(runs(seen, name) and not says(seen, name) and pids(seen, name) == pids(after, name),
                 f"{at}: it runs, in one monitor {pids(seen, name)}, and waits for nothing: {says(seen, name)!r}")
            want(guest(seen, name) == guest(before, name), f"{at}: exec works, the machine's own Linux is the same, its disk takes a write")
    lines = [json.loads(line) for line in (folder / "caller.jsonl").read_text().splitlines()]
    answers = [line for line in lines if "answer" in line]
    counts = [line["answer"]["count"] for line in answers]
    # The round itself ends the caller, in the middle of a question at most.
    want(answers and not any("end" in line for line in lines) and counts == list(range(counts[0], counts[0] + len(counts))),
         f"stays: one TCP connection was open all the time: {len(answers)} answers, none missing")
    right = sum(hashlib.sha256(f"{meta['value']} {line['answer']['q']}".encode()).hexdigest() == line["answer"]["proof"] for line in answers)
    want(right == len(answers) > 0, f"stays: the value that is only in its memory was right in {right} of {len(answers)} answers")
    # The old Linux answers for a moment after its last word. An answer counts from two seconds after it.
    late = [line["ns"] for line in answers if line["ns"] > int(crash["asked_ns"]) + 2_000_000_000]
    times = [line["ns"] for line in answers]
    longest = max((b - a for a, b in zip(times, times[1:])), default=0)
    want(len(late) > 100, f"stays: {len(late)} of them later than 2 s after the crash; the longest time between two was {longest / 1e9:.3f} s")
    want(bool(used["point"].get("id")), f"stays: a point of it was made: {used['point'].get('id')}")

    print("  lost, which was kept, and a record of it was damaged")
    for at in ["after", "after-again"]:
        want(not pids(looks[at], "lost") and "did not come back" in says(looks[at], "lost"), f"{at}: it is not started: {says(looks[at], 'lost')!r}")
    want(used["lost_is_free"] is not None and guest(last, "lost") not in (None, guest(before, "lost")),
         "a person stopped and started it: it runs from its disks")

    print("  plain, which was not kept")
    for at, seen in looks.items():
        want(guest(seen, "plain") not in (None, guest(before, "plain")) and "started again from its disks" in says(seen, "plain"),
             f"{at}: it was started again from its disks and says so: {says(seen, 'plain')!r}")
    want("not protected" in says(after, "plain"), "it says that it had not been protected")
    want(guest(after, "plain") == guest(last, "plain"), "it was started again once")
    print(f"{folder.name}: {len(wrong)} of the points above are not as they have to be. Load of the computer at the end: {meta['load']}")
    return 1 if wrong else 0


def check(folder):
    folder = pathlib.Path(folder)
    if (folder / "faults.txt").read_text().strip():
        print(f"INVALID {folder.name}: the server died of the computer under it")
        return 3
    if (folder / "broke_off.txt").exists():
        print(f"INCOMPLETE {folder.name}: {(folder / 'broke_off.txt').read_text().strip()}")
        return 2
    meta = json.loads((folder / "meta.json").read_text())
    if meta.get("crash"):
        return check_crash(folder, meta)
    names = ["meta", "before", "end", "after", "after-again", "use", "at-the-end"]
    meta, before, ended, after, afterwards, used, last = (json.loads((folder / f"{name}.json").read_text()) for name in names)
    looks = {"after": after, "after-again": afterwards, "at-the-end": last}
    wrong = []

    def want(true, what):
        print(f"  {'yes' if true else 'NO '} {what}")
        if not true:
            wrong.append(what)

    def guest(seen, name):
        return (seen["machines"][name].get("inside", {}).get("out") or [None])[0]

    def pids(seen, name):
        return [(one["pid"], one["began"]) for one in seen["machines"][name]["monitors"]]

    def says(seen, name):
        return seen["machines"][name]["get"].get("waiting") or ""

    print(f"{folder.name}: tree {meta['tree']}. Not a crash: the server's Linux went on, only its name for the worker changed.")
    want(all(guest(before, name) for name in NAMES), "before: all four machines answer")
    want(all("not protected" in says(before, name) for name in NAMES),
         f"before: each says that it is not protected: {says(before, 'stays')!r}")
    want(before["boot"] != after["boot"] == ended["boot"], "the worker started under another boot id than it ran in before")

    print(f"  stays, whose monitor went on (its file was taken away after {ended['taken_back']} s)")
    want(ended["taken_back"] is not None, "the worker took it back")
    for name, seen in looks.items():
        same = pids(seen, "stays") == pids(before, "stays") and len(pids(seen, "stays")) == 1
        want(same and seen["machines"]["stays"]["get"]["phase"] == "running", f"{name}: it runs, in the same monitor {pids(seen, 'stays')}")
        want(guest(seen, "stays") == guest(before, "stays") and seen["machines"]["stays"]["inside"]["code"] == 0,
             f"{name}: exec works, the machine's own Linux is the same, its disk takes a write")
    lines = [json.loads(line) for line in (folder / "caller.jsonl").read_text().splitlines()]
    answers = [line["answer"] for line in lines if "answer" in line]
    counts = [answer["count"] for answer in answers]
    # The round itself ends the caller, in the middle of a question at most.
    want(len(answers) > 500 and not any("end" in line for line in lines) and counts == list(range(counts[0], counts[0] + len(counts))),
         f"one TCP connection was open all the time: {len(answers)} answers, none missing")
    right = sum(hashlib.sha256(f"{meta['value']} {answer['q']}".encode()).hexdigest() == answer["proof"] for answer in answers)
    want(right == len(answers) > 0, f"the value that is only in its memory was right in {right} of {len(answers)} answers")
    want(bool(used["point"].get("id")), f"a point of it was made: {used['point'].get('id')}")

    print("  lost, whose monitor was killed, with a file")
    for name in ["after", "after-again"]:
        want(not pids(looks[name], "lost") and WHY in says(looks[name], "lost"), f"{name}: it is not started: {says(looks[name], 'lost')!r}")
    want(used["lost_is_free"] is not None and guest(last, "lost") not in (None, guest(before, "lost")),
         "a person stopped and started it: it runs from its disks")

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
    want(guest(after, "plain") == guest(last, "plain"), "it was started again once")
    print(f"{folder.name}: {len(wrong)} of the points above are not as they have to be")
    return 1 if wrong else 0


if __name__ == "__main__":
    what, rest = sys.argv[1], sys.argv[2:]
    if what == "check":
        sys.exit(check(*rest))
    if what.startswith("make"):
        print(make(what == "make-kept"))
    else:
        parts = {"look": look, "end": end, "again": again, "use": use, "protected": protected, "damage": damage, "back": back,
                 "use-kept": use_kept}
        print(json.dumps(parts[what](rest[0].split(",")), indent=1))
