"""Observe the three guest resets on the same clock as server.sh."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json
import os
from pathlib import Path
import socket
import subprocess
import time

SERVER = Path(__file__).with_name("server.sh")
SERVERS = (60, 61, 62)


def clock():
    return time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)


def server(n, action, *args):
    return subprocess.run([SERVER, action, str(n), *args], check=True, text=True,
                          stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, timeout=40).stdout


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
    stream = stack.enter_context(sock.makefile("rw"))
    if "QMP" not in json.loads(stream.readline()):
        raise ValueError("QMP greeting")
    stream.write('{"execute":"qmp_capabilities"}\n')
    stream.flush()
    if "return" not in json.loads(stream.readline()):
        raise ValueError("QMP negotiation")
    return stream


def observe(n, stream):
    report = fields(server(n, "crash", "--restart", "1"))
    seen = clock()
    if report["planted"] != "sysrq" or "Kernel panic - not syncing: sysrq" not in report["panic"]:
        raise ValueError(f"wrong panic {n}")
    for _ in range(128):
        event = json.loads(stream.readline())
        if event.get("event") == "RESET":
            reset = clock()
            if not event["data"]["guest"] or reset <= seen:
                raise ValueError("unexpected reset")
            return dict(server=n-59, panic_seen_ns=seen, reset_ns=reset, **report,
                        reason=event["data"]["reason"])
    raise ValueError("missing reset")


SECOND = 1_000_000_000  # nanoseconds


def bound(rows):
    """The three crashes are one event. The answer is how long it took from the earliest request
    until the panic was seen on the last console."""
    if [r["server"] for r in rows] != [1, 2, 3]:
        raise ValueError("missing server")
    asked, seen, reset = ([int(r[k]) for r in rows] for k in ("asked_ns", "panic_seen_ns", "reset_ns"))
    width = max(seen) - min(asked)
    if width > SECOND or any(a > b for a, b in zip(asked, seen)):
        raise ValueError(f"invalid panic window {width} ns")
    # A server that stood still for longer than the others was away at another time than they were.
    if max(reset) - min(reset) > SECOND or any(a >= b for a, b in zip(seen, reset)):
        raise ValueError(f"the resets are {max(reset) - min(reset)} ns apart, or one came before its panic")
    return width


def main():
    with ExitStack() as stack:
        if not (Path(os.environ["AYW_STATE"]) / ("cluster-" + os.environ["AYW_NET"]) / "owner").is_file():
            raise ValueError("not this cluster")
        streams = [monitor(n, stack) for n in SERVERS]
        with ThreadPoolExecutor(max_workers=3) as workers:
            rows = list(workers.map(observe, SERVERS, streams))
    for row in rows:
        print(json.dumps(row), flush=True)
    width = bound(rows)
    print(json.dumps({"panic_window_ns": width}))


if __name__ == "__main__":
    main()
