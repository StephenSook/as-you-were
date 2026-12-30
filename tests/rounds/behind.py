"""One worker of three servers crashes and comes back. When does it follow the cluster's log again?

Every change of a cluster reaches a worker through the log that the leading control node sends it. Here the leader stays,
and only server 3 with its worker crashes, again and again:

  crash     its Linux panics
  held      its Linux panics while the worker has a change that it was sent and has not answered: it was stopped (SIGSTOP)
            just before. This is what a crash can meet by chance, made to happen every time

  behind.py <new folder> [--crash 3] [--held 3]
  behind.py <folder of a run> --facts <commit>   writes facts.txt there: the numbers that a text may name (tests/facts.py)

One line for each time in the folder's behind.jsonl. `follows_s` is the time from the worker's start until a machine runs
there that was asked for after it; null if none did within two minutes. `down_s` is the time from the order to crash until
the worker's start. Then the leading control node is started again,
and `follows_after_leader_s` says how long it took from there. The folder of each time has the journals and the
connections that the log goes by, as the Linux at each end shows them; they name addresses."""
import argparse
from contextlib import ExitStack
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from cluster import DESK, SERVERS, Machine
from key_search import searched_after, why_not
from run import locked_server
from virtax import Rig, session
from witness import save

HIT, WORKER, CONTROL = Rig(62), "worker-3", "ctl-3"
WAIT = 120  # seconds


def leader():
    return json.loads(Rig(DESK).call("ssh", "timeout 4 vx node list --json", timeout=8))["leader"]


def server_of(control):
    return Rig(59 + int(control[-1]))


def until(probe, seconds):
    """What it said, or None, and then why not is printed. A server that is away has no answer yet."""
    end, why = time.monotonic() + seconds, "it said no"
    while time.monotonic() < end:
        try:
            if said := probe():
                return said
            why = "it said no"
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            why = f"{type(exc).__name__}: {exc}"
        time.sleep(.2)
    print(f"{probe.__name__} not within {seconds} s, at last {why}", flush=True)
    return None


def led_from_elsewhere():
    """Not from the server that crashes: another leader opens new connections, and that is not the question."""
    for _ in range(6):
        if (led := until(leader, 30)) != CONTROL:
            return led
        # One that is back at once goes on leading. The others wait two seconds for it at the most.
        HIT.call("ssh", "systemctl stop virtax-control; sleep 5; systemctl start virtax-control", timeout=60)
        time.sleep(2)
    raise RuntimeError("server 3 leads again and again")


def worker():
    """Since when it runs, on this server's own clock, and the time there now."""
    # systemd tells them in an order of its own, so each comes with its name.
    *unit, uptime, boot = HIT.call("ssh", "systemctl show virtax-worker -p ActiveState -p ExecMainStartTimestampMonotonic; "
                                   "cat /proc/uptime /proc/sys/kernel/random/boot_id", timeout=6).splitlines()
    said = dict(line.split("=", 1) for line in unit)
    return dict(active=said["ActiveState"] == "active", since=int(said["ExecMainStartTimestampMonotonic"]) / 1e6,
                now=float(uptime.split()[0]), boot=boot)


def evidence(folder, led):
    folder.mkdir()
    away = f"192.168.{os.environ['AYW_NET']}.72"
    (folder / "leader-to-worker.txt").write_text(server_of(led).call("ssh", f"ss -Htnoi dst {away} dport = :7402"))
    (folder / "worker.txt").write_text(HIT.call("ssh", "ss -Htn sport = :7402"))
    for number in SERVERS:
        for unit in ("worker", "control"):
            (folder / f"{number}-{unit}.txt").write_text(Rig(number).call(
                # ignored: no line in that time is an answer too, and is written down as such
                "ssh", f"journalctl --no-pager -o short-precise -u virtax-{unit} --since -5min || true", timeout=60))


def once(root, n, kind, m, owner):
    disk, net = m.disk(owner), m.make(owner, "network", "create")["id"]
    led, before = led_from_elsewhere(), worker()
    if kind == "held":
        HIT.call("ssh", "kill -STOP $(systemctl show virtax-worker -P MainPID)", timeout=6)
        m.make(owner, "network", "create")
        time.sleep(.3)
    ordered = time.monotonic()
    HIT.call("crash", "--restart", "1", timeout=60)
    now = until(lambda: (w := worker())["active"] and w["boot"] != before["boot"] and w, 90)
    if now is None:
        raise RuntimeError("the worker did not start again")
    started = time.monotonic() - (now["now"] - now["since"])

    def asked():
        return m.make(owner, "machine", "create", disk, "--cpus", "1", "--memory", "512M", "--net", "eth0=" + net,
                      command=("--", "sleep", "infinity"))["id"]

    def runs():
        return json.loads(m.vx("machine", "get", m.machine, "--json", timeout=6))["phase"] == "running"

    # The cluster takes nothing for a worker that it has not heard yet.
    m.machine = until(asked, 60)
    asked_s = round(time.monotonic() - started, 2)
    follows = until(runs, WAIT)
    took, after = round(time.monotonic() - started, 2), None
    row = dict(n=n, kind=kind, leader=led, leader_then=leader(), down_s=round(started - ordered, 2), asked_s=asked_s,
               follows_s=took if follows else None, load=os.getloadavg()[0])
    evidence(root / f"{n}-{kind}", led)
    if not follows:
        again = time.monotonic()
        server_of(led).call("ssh", "systemctl restart virtax-control", timeout=100)
        if until(runs, WAIT):
            after = round(time.monotonic() - again, 2)
        evidence(root / f"{n}-{kind}-then", until(leader, 30) or led)
    save(root / "behind.jsonl", dict(row, follows_after_leader_s=after))
    print(f"{n} {kind}:", f"followed after {took} s" if follows else
          f"did not follow in {took} s, and then {after} s after another start of the leader", flush=True)
    if not follows and after is None:
        raise RuntimeError("it does not follow another leader either")


def in_turn(crash, held):
    """A computer that gets busier then does not hit one kind alone."""
    return [kind for i in range(max(crash, held)) for kind, n in (("crash", crash), ("held", held)) if i < n]


def facts(folder, commit):
    if why := why_not(folder, "behind.jsonl"):
        raise ValueError(f"{folder}: {why}")
    rows, name = [json.loads(line) for line in (folder / "behind.jsonl").read_text().splitlines()], folder.resolve().name
    with (folder / "facts.txt").open("w", encoding="utf-8", newline="\n") as f:
        for kind in sorted({row["kind"] for row in rows}):
            took = [row["follows_s"] for row in rows if row["kind"] == kind]
            some = [t for t in took if t is not None]
            found = [dict(id=f"{name}-{kind}-followed", value=len(some), unit="times", n=len(took), worst=None)]
            if some:
                found.append(dict(id=f"{name}-{kind}-follows-s", value=round(statistics.median(some), 1), unit="seconds",
                                  n=len(some), worst=round(max(some), 1)))
            for fact in found:
                f.write("FACT " + json.dumps(dict(fact, commit=commit, run=name)) + "\n")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("folder", type=Path)
    p.add_argument("--crash", type=int, default=3)
    p.add_argument("--held", type=int, default=3)
    p.add_argument("--facts", metavar="COMMIT")
    args = p.parse_args()
    if args.facts:
        return facts(args.folder, args.facts)
    args.folder.mkdir(mode=0o700)
    plan = in_turn(args.crash, args.held)
    with searched_after(args.folder), ExitStack() as stack:
        for number in (*SERVERS, DESK):
            stack.enter_context(locked_server(Rig(number)))
        save(args.folder / "about.json", dict(virtax=Machine(2).vx("version").strip(), plan=plan))
        for n, kind in enumerate(plan, 1):
            with session(f"behind-{os.getpid()}-{n}") as owner:
                # A new one for worker-3 each time: the time limit of the last clean-up stays with the old one.
                once(args.folder, n, kind, Machine(2), owner)


if __name__ == "__main__":
    main()
