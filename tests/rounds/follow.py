"""Runs in the server for follow.sh. Each line is one check, and the last one counts them."""
import fcntl
import ipaddress
import json
import os
import random
import re
import shutil
import signal
import statistics
import subprocess
import sys
import threading
import time

LIST = "/keep/raise/net.json"
LOCK = "/keep/raise/net.lock"
PROGRAM = "/usr/lib/raise/raise-net"
SIGN = "/run/raise/followed"
OTHER = "/root/another/net.json"
CHECKS = 22
checks = []


def check(name, good, found):
    checks.append(good)
    print("ok   " if good else "FAIL ", name + ":", found, flush=True)


def run(*command):
    return subprocess.run(command, capture_output=True, text=True)


def vx(*words):
    done = run("vx", *words, "--json")
    if done.returncode:
        raise SystemExit(f"vx {' '.join(words)}: {done.stderr.strip()}")
    return json.loads(done.stdout) if done.stdout.strip() else {}


def read():
    with open(LIST) as file:
        return json.load(file)


def ports():
    """The public ports in the list, each as address:port/protocol."""
    table = next(t for t in read()["ingress"]["tables"] if t["name"] == "VIRTAX_PUBLIC")
    found = set()
    for entry in table["entries"]:
        key = bytes.fromhex(entry.split()[0])
        protocol = {6: "tcp", 17: "udp"}[key[6]]
        found.add(f"{'.'.join(map(str, key[:4]))}:{int.from_bytes(key[4:6], 'big')}/{protocol}")
    return found


def nets():
    return {tap["name"] for tap in read()["taps"]}


def positions(path):
    """The position in the cluster's state that each net has in this list, and the list without them."""
    with open(path) as file:
        known = json.load(file)
    found, known["number"] = {}, 0
    for whose in ("worker", "ingress"):
        for table in (known[whose] or {"tables": []})["tables"]:
            if table["name"] != "VIRTAX_NETS":
                continue
            for at, entry in enumerate(table["entries"]):
                key, value = entry.split()
                found[whose, key] = int.from_bytes(bytes.fromhex(value)[8:16], "little")
                table["entries"][at] = key + value[:16] + value[32:]
    return found, known


def taps():
    """Those that virtax has now. It takes one away some seconds after its net."""
    return set(os.listdir("/sys/fs/bpf/virtax-net/taps"))


def until(there, most=10):
    """How long it takes from now on, or None."""
    start = time.monotonic()
    while time.monotonic() - start < most:
        if there():
            return time.monotonic() - start
        time.sleep(0.002)
    return None


def allocate(machine, net):
    made = vx("port", "allocate", RANGE, "tcp", "--to", f"{machine}:{net}:8080")
    return made["id"], f"{made['address']}:{made['port']}/tcp"


def status():
    done = run(PROGRAM, "status", LIST)
    return done.returncode, done.stdout.strip()


def signed():
    """When the program last found the list right, and how long ago that is, in seconds."""
    with open(SIGN) as file:
        at = int(file.read()) / 1000
    return at, time.clock_gettime(time.CLOCK_BOOTTIME) - at


def fact(name, value, unit, n, worst):
    """A measured number that a text may name (tests/facts.py)."""
    if COMMIT:
        print("FACT " + json.dumps({"id": name, "value": value, "unit": unit, "n": n, "worst": worst, "commit": COMMIT,
                                    "run": f"tests/rounds/follow.sh 1 {many}"}))


def told(name, times, after="vx was done"):
    """Every one was seen, and how late the latest was."""
    seen = [t for t in times if t is not None]
    text = f"{len(seen)} of {len(times)}"
    if seen:
        text += f", {statistics.median(seen) * 1000:.0f} ms after {after} (median), {max(seen) * 1000:.0f} ms at most"
    check(name, len(seen) == len(times), text)


many, COMMIT = int(sys.argv[1]), sys.argv[2]
machine = next(m for m in vx("machine", "list")["machines"] if m["phase"] == "running")
net = next(d for d in machine["shape"]["devices"] if d["kind"] == "net")
machine, network, net = machine["id"], net["network"], net["name"]
its = vx("range", "list")["ranges"][0]
RANGE = its["name"]
# The ports below are made without --from, so whoever can reach their address reaches the machine.
if any(ipaddress.ip_network(block).is_global for block in its["blocks"]):
    raise SystemExit(f"the range {RANGE} has an address of the open internet: this is for a virtual server of tests/qemu/server.sh")

# Files as an earlier build left them: everybody could read them.
run("systemctl", "stop", "raise-net")
run("rm", "-f", LIST)
os.makedirs(os.path.dirname(LIST), exist_ok=True)
open(LOCK, "a").close()
os.chmod(LOCK, 0o644)
code, text = status()
check("no list, no program", code == 1 and "no program follows" in text and "there is no list" in text, repr(text))
run("systemctl", "start", "raise-net")
check("the first list", until(lambda: status()[0] == 0) is not None, status())
modes = {path: oct(os.stat(path).st_mode & 0o777) for path in (LIST, LOCK)}
check("only root can read it and what stands beside it", set(modes.values()) == {"0o600"}, modes)
asked = run("setpriv", "--reuid=65534", "--regid=65534", "--clear-groups", PROGRAM, "status", LIST)
check("who may not read it is not told that all is well", asked.returncode == 1 and "NOT PROTECTED" in asked.stdout,
      repr(asked.stdout.strip()))

came, went = [], []
for _ in range(many):
    port, name = allocate(machine, net)
    came.append(until(lambda: name in ports()))
    vx("port", "release", port)
    went.append(until(lambda: name not in ports()))
told("new public ports in the list", came)
new = came
told("public ports given back", went)

came, went = [], []
for _ in range(max(many // 4, 1)):
    before = taps()
    vx("machine", "plug", machine, "net", "more", network)
    came.append(until(lambda: len(nets() - before) == 1))
    vx("machine", "unplug", machine, "more")
    gone = until(lambda: taps() == before) is not None
    went.append(until(lambda: nets() == before) if gone else None)
told("new nets of a machine in the list", came)
new = [round(t * 1000) for t in new + came if t is not None]
if new:
    fact("network-list-new", round(statistics.median(new)), "ms until a new port or net is in the list", len(new), max(new))
told("nets taken away", went, "their tap was gone")


# Nothing happens now. virtax counts the states of its cluster beside each net, and that number goes on by itself.
def used():
    return int(run("systemctl", "show", "-p", "CPUUsageNSec", "--value", "raise-net").stdout)


number, before = read()["number"], used()
time.sleep(30)
lists, share = read()["number"] - number, round((used() - before) / 30e7, 2)
check("30 s without a change", lists == 0, f"{lists} lists, {share} % of a processor")
# So the list is behind by positions, and by nothing else.
asked = run(PROGRAM, "take", OTHER)
if asked.returncode:
    raise SystemExit(f"a list of now: {asked.stderr.strip()}")
(listed, rest), (now, all_else) = positions(LIST), positions(OTHER)
shutil.rmtree(os.path.dirname(OTHER))
behind = sum(now.get(net, -1) > at for net, at in listed.items())
check("a list that is behind by a position alone is right", behind > 0 and rest == all_else and status()[0] == 0,
      f"{behind} of {len(listed)} nets have a later position now, all else is the same: {rest == all_else}, {status()}")
fact("network-list-idle", share, "% of one processor while nothing changes", 1, share)

mode = oct(os.stat(SIGN).st_mode & 0o777)
check("the sign that somebody looks after it", 0 <= signed()[1] < 20 and mode == "0o600", f"{signed()[1]:.1f} s old, {mode}")

# A folder where the new list is written first: it cannot be exchanged, and so no sign may say that all is well.
os.mkdir("/keep/raise/net.new")
port, name = allocate(machine, net)
gone = until(lambda: not os.path.exists(SIGN))
check("no sign while no list can be written", gone is not None, f"gone {gone} s after a new port")
# Whoever follows another list at that moment says nothing about this one.
other = subprocess.Popen([PROGRAM, "follow", OTHER], stdout=subprocess.DEVNULL)
follows = until(lambda: os.path.exists(OTHER)) is not None
none = until(lambda: os.path.exists(SIGN), 12) is None and other.poll() is None
other.terminate()
other.wait()
shutil.rmtree(os.path.dirname(OTHER), ignore_errors=True)
check("another list has no sign", follows and none, f"it was made: {follows}, no sign for 12 s: {none}")
os.rmdir("/keep/raise/net.new")
back = until(lambda: name in ports() and os.path.exists(SIGN), 20)
check("a sign once more", back is not None, f"{back} s after a list can be written")
vx("port", "release", port)

# Without the program a new port is not in the list, and that has to be said with its name.
run("systemctl", "stop", "raise-net")
port, name = allocate(machine, net)
named = until(lambda: f"{name} came after" in status()[1])
code, text = status()
check("a port while the program is away", named is not None and code == 1 and "no program follows" in text, repr(text))
with open(LOCK) as held:
    fcntl.lockf(held, fcntl.LOCK_SH)
    code, text = status()
check("another one holds the file for reading", code == 1 and "no program follows" in text, repr(text))
# The sign of the program that was stopped is still there. The next one may not stand beside it, whoever has the lock.
there = os.path.exists(SIGN)
with open(LOCK, "r+") as held:
    fcntl.lockf(held, fcntl.LOCK_EX)
    run("systemctl", "start", "raise-net")
    gone = until(lambda: not os.path.exists(SIGN))
check("a sign from before it began", there and gone is not None, f"there: {there}, gone {gone} s after")
check("and when it is back", until(lambda: status()[0] == 0) is not None, status())
vx("port", "release", port)


# Whole or not at all: the program is killed again and again while ports come and go, and a reader never finds half a list.
def reader(file, reads, over):
    while not over.is_set():
        try:
            with open(file) as opened:
                json.load(opened)
            reads["whole"] += 1
        except (ValueError, FileNotFoundError):
            reads["broken"] += 1


def killer(kills, over):
    while not over.is_set():
        pid = int(run("systemctl", "show", "-p", "MainPID", "--value", "raise-net").stdout)
        if pid:
            os.kill(pid, signal.SIGKILL)
            kills.add(pid)
        time.sleep(random.uniform(0.6, 1.4))


reads, kills, over = {"whole": 0, "broken": 0}, set(), threading.Event()
threads = [threading.Thread(target=reader, args=(LIST, reads, over)), threading.Thread(target=killer, args=(kills, over))]
for thread in threads:
    thread.start()
for _ in range(many):
    vx("port", "release", allocate(machine, net)[0])
    time.sleep(0.2)
over.set()
for thread in threads:
    thread.join()
check("killed while it writes", len(kills) >= 3 and reads["whole"] > 0 and not reads["broken"], f"{len(kills)} times, {reads}")
check("it comes back by itself", until(lambda: status()[0] == 0) is not None, status())

# The reader has to be able to find half a list: here the same text is written in place.
with open(LIST) as file:
    text = file.read()
reads, over = {"whole": 0, "broken": 0}, threading.Event()
thread = threading.Thread(target=reader, args=("/root/in-place.json", reads, over))
thread.start()
for _ in range(300):
    with open("/root/in-place.json", "w") as file:
        file.write(text[: len(text) // 2])
        file.flush()
        file.write(text[len(text) // 2:])
over.set()
thread.join()
check("CONTROL, a list written in place", reads["broken"] > 0, f"{reads}")

# A server that has no machine yet has a list as well, and the machine that comes is in the next one.
run("rm", "-f", "/root/in-place.json")
running = [m["id"] for m in vx("machine", "list")["machines"] if m["phase"] == "running"]
for one in running:
    vx("machine", "stop", one)
until(lambda: not taps(), 60)
run("systemctl", "stop", "raise-net")
run("rm", "-f", LIST)
run("systemctl", "start", "raise-net")
empty = until(lambda: status()[0] == 0) is not None and not taps() and not nets()
found = status()
for one in running:
    vx("machine", "start", one)
back = until(lambda: len(taps()) >= len(running) and status()[0] == 0 and nets() == taps(), 60)
check("a list without a machine, and then with it", empty and back is not None, found)

journal = run("journalctl", "-u", "raise-net", "-o", "cat", "--no-pager", "--since", "-10min").stdout
print("reasons in the journal:", sorted(set(re.findall(r"NOT PROTECTED: .*", journal))))
good = all(checks) and len(checks) == CHECKS
print(f"{'PASS' if good else 'FAIL'} {sum(checks)} of {CHECKS} checks, {many} ports")
sys.exit(0 if good else 1)
