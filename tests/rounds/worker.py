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


def make():
    net = json.loads(vx("network", "create", "--name", "worker", "--json"))["id"]
    source, program = open("/root/python.disk").read().strip(), open("/run/plain_guest.py").read()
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


def check(folder):
    folder = pathlib.Path(folder)
    if (folder / "faults.txt").read_text().strip():
        print(f"INVALID {folder.name}: the server died of the computer under it")
        return 3
    if (folder / "broke_off.txt").exists():
        print(f"INCOMPLETE {folder.name}: {(folder / 'broke_off.txt').read_text().strip()}")
        return 2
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
    if what == "make":
        print(make())
    else:
        print(json.dumps({"look": look, "end": end, "again": again, "use": use}[what](rest[0].split(",")), indent=1))
