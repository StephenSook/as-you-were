"""Crash servers of the cluster at once and see how each one comes back, on the same clock as server.sh.

  cluster_crash.py 1 2 3            all three, or only the named ones
  cluster_crash.py 2@0 1@1.5 3@20   all three, each at a moment of its own, in seconds after the first one

With AYW_RIG=metal they are rented ones: no computer under them tells of a reset, so another Linux that can be logged in to
says it. Firmware needs minutes, and not the same time on each server."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import time

METAL = os.environ.get("AYW_RIG") == "metal"
SERVER = Path(__file__).parents[1] / ("metal" if METAL else "qemu") / "server.sh"
ALL = (1, 2, 3)


def clock():
    return time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)


def server(n, action, *args):
    return subprocess.run([SERVER, action, str(n), *args], check=True, text=True,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, timeout=120).stdout


def fields(text):
    return dict(line.split("=", 1) for line in text.splitlines())


def monitor(n, stack):
    state = fields(server(n, "show"))
    folder = Path(os.environ["AYW_STATE"]).absolute() / f"ayw{os.environ['AYW_NET']}-{n}"
    proc = Path("/proc") / str(int(state["pid"]))
    cmd = (proc / "cmdline").read_bytes().decode().split("\0")
    if (Path(state["folder"]) != folder or (proc / "exe").resolve().name != "qemu-system-x86_64"
            or cmd[cmd.index("-name")+1] != folder.name
            or not any(a.startswith(f"file={folder}/disk.qcow2,") for a in cmd)):
        raise ValueError(f"wrong guest {n}")
    if server(n, "ssh", "cat /sys/module/kernel/parameters/crash_kexec_post_notifiers").strip() not in ("0", "N"):
        raise ValueError("crash post notifiers")
    sock = stack.enter_context(socket.socket(socket.AF_UNIX))
    sock.settimeout(30)
    sock.connect(str(folder / "qmp"))
    stream, buffer = stack.enter_context(sock.makefile("rb", buffering=0)), bytearray()
    if "QMP" not in json.loads(stream.readline()):
        raise ValueError("QMP greeting")
    sock.sendall(b'{"execute":"qmp_capabilities"}\n')
    if "return" not in json.loads(stream.readline()):
        raise ValueError("QMP negotiation")
    return sock, buffer, Path(state["console"])


# A crash leaves its record to the Linux that it starts, and names it on that one's command line.
SECOND_LINUX = re.compile(rb"^(?:\[[ \d.]+\] )?Kernel command line: .*\belfcorehdr=", re.M)
RESET, SECOND = "reset", "second_linux"


def events(sock, buffer):
    """What the test server's own computer said since the last call, and never waits for more."""
    sock.setblocking(False)  # A flag for one call does not do it: with a time limit on the socket Python waits for that.
    try:
        while part := sock.recv(1 << 16):
            buffer += part
        raise ValueError("the server ended")
    except BlockingIOError:
        pass
    *lines, rest = buffer.split(b"\n")
    buffer[:] = rest
    return [json.loads(line) for line in lines]


def comeback(sock, buffer, console, start, seconds=40):
    """How the server comes back, and when that was seen: it starts again as a computer does, or the crash starts a second
    Linux. That one needs no reset, so the console has to show it."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        with console.open("rb") as f:
            f.seek(start)
            if SECOND_LINUX.search(f.read()):
                return dict(back=SECOND, back_ns=clock(), reason=None)
        for event in events(sock, buffer):
            if event.get("event") == "RESET":
                if not event["data"]["guest"]:
                    raise ValueError("it was reset from outside")
                return dict(back=RESET, back_ns=clock(), reason=event["data"]["reason"])
        time.sleep(.02)
    raise ValueError("it did not come back")


def observe(n, watched):
    sock, buffer, console = watched
    events(sock, buffer)
    report = fields(server(n, "crash", "--restart", "1"))
    seen = clock()
    if report["planted"] != "sysrq" or "Kernel panic - not syncing: sysrq" not in report["panic"]:
        raise ValueError(f"wrong panic {n}")
    return dict(server=n-59, panic_seen_ns=seen, **comeback(sock, buffer, console, int(report["console_from"])), **report)


def another(n, before):
    """Is there a login, and at another start of Linux?"""
    try:
        return server(n, "ssh", "cat /proc/sys/kernel/random/boot_id").strip() not in ("", before)
    except subprocess.SubprocessError:
        return False


def observe_metal(n, folder, seconds=1500):
    report = fields(server(n, "crash", "--restart", "1"))
    seen, console = clock(), folder / f"metal-{n}" / "console.txt"
    # Its watchdog runs since then, and would end the next Linux too. This stops it there, however this program ends.
    with (folder / f"metal-{n}" / "wait.txt").open("w") as said:
        subprocess.Popen([SERVER, "wait", str(n)], stdin=subprocess.DEVNULL, stdout=said, stderr=said, start_new_session=True)
    start, begun = int(report["console_from"]), time.monotonic()
    row = dict(report, server=n-59, rig="metal", panic_seen_ns=seen)
    while (passed := time.monotonic() - begun) < seconds:
        with console.open("rb") as f:
            f.seek(start)
            second = SECOND_LINUX.search(f.read().replace(b"\r", b""))
        # A login at a server that is gone takes seconds to fail, and in them nobody would read its console.
        if second or passed > 10 and another(n, report["boot_before"]):
            return dict(row, back=SECOND if second else RESET, back_ns=clock(), reason=None)
        time.sleep(.02)
    raise ValueError("it did not come back")


SEC = 1_000_000_000  # nanoseconds
LONGEST = 60  # s from the first crash to the last one


def planned(words):
    """Which server crashes when, as `2@0 1@1.5 3@20` says it: each of the three once, in the order of their crashes."""
    found = [re.fullmatch(r"([123])@(\d\d?(?:\.\d)?)", word) for word in words]
    plan = {int(one[1]): float(one[2]) for one in found if one}
    times = list(plan.values())
    if len(found) != len(ALL) or sorted(plan) != list(ALL) or times != sorted(times) or times[0] != 0 or times[-1] > LONGEST:
        raise ValueError("each of the three servers once, the first at 0, and the last not after a minute")
    return plan


def apart(rows, plan):
    """Each of the three crashes by itself. The answer is how long after the first order each one was given, in seconds. An
    order may be a second beside its time, and each server was away when its panic was seen."""
    if [r["server"] for r in rows] != list(ALL) or sorted(plan) != list(ALL):
        raise ValueError("missing server")
    asked, seen, back = ({r["server"]: int(r[k]) for r in rows} for k in ("asked_ns", "panic_seen_ns", "back_ns"))
    after = {n: (asked[n] - min(asked.values())) / SEC for n in plan}
    for n, wanted in plan.items():
        if not asked[n] <= seen[n] <= asked[n] + SEC or back[n] <= seen[n]:
            raise ValueError(f"invalid panic of server {n}")
        if abs(after[n] - wanted) > 1:
            raise ValueError(f"server {n} crashed {after[n]:.1f} s after the first one, and not {wanted} s")
    return after


def bound(rows, servers=ALL):
    """The crashes of these servers are one event. The answer is how long it took from the earliest request
    until the panic was seen on the last console."""
    if [r["server"] for r in rows] != list(servers):
        raise ValueError("missing server")
    asked, seen, back = ([int(r[k]) for r in rows] for k in ("asked_ns", "panic_seen_ns", "back_ns"))
    width = max(seen) - min(asked)
    if width > SEC or any(a > b for a, b in zip(asked, seen)):
        raise ValueError(f"invalid panic window {width} ns")
    # There has to be a moment at which all of them were away.
    if min(back) <= max(seen):
        raise ValueError("one was back before the last one was gone")
    # A server that stood still for longer than the others was away at another time than they were.
    for kind in (RESET, SECOND):
        times = [int(r["back_ns"]) for r in rows if r["back"] == kind and (r.get("rig"), kind) != ("metal", RESET)]
        if times and max(times) - min(times) > SEC:
            raise ValueError(f"those with {kind} came back {max(times) - min(times)} ns apart")
    return width


def main(words):
    try:
        plan = planned(words) if "@" in "".join(words) else None
        servers = list(ALL) if plan else [int(n) for n in words]
    except ValueError as exc:
        raise SystemExit(f"{exc}\n{__doc__}") from exc
    if not servers or servers != sorted(set(servers) & set(ALL)) or plan and METAL:
        raise SystemExit(__doc__)
    with ExitStack() as stack:
        if not (Path(os.environ["AYW_STATE"]) / ("cluster-" + os.environ["AYW_NET"]) / "owner").is_file():
            raise ValueError("not this cluster")
        if METAL:
            meeting = stack.enter_context(tempfile.TemporaryDirectory())
            os.environ["AYW_TOGETHER"] = f"{meeting}:{len(servers)}"
            see, watched = observe_metal, [Path(os.environ["AYW_STATE"])] * len(servers)
        else:
            see, watched = observe, [monitor(n + 59, stack) for n in servers]
        begin = time.monotonic()

        def crash(n, watching):
            time.sleep(max(0, begin + plan[n] - time.monotonic()) if plan else 0)
            return see(n + 59, watching)

        with ThreadPoolExecutor(len(servers)) as workers:
            rows = list(workers.map(crash, servers, watched))
    for row in rows:
        print(json.dumps(row), flush=True)
    print(json.dumps({"after_s": apart(rows, plan)} if plan else {"panic_window_ns": bound(rows, servers)}))


if __name__ == "__main__":
    main(sys.argv[1:])
