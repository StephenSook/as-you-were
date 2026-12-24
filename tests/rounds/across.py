#!/usr/bin/env python3
"""Does a full packet of a machine arrive at a machine on another server?

A packet of a machine that goes to another server is wrapped, and then it is 50 bytes longer. virtax gives a machine 1,450
bytes for one packet, so between the servers it is 1,500. Many private networks of providers carry less. Then small packets
arrive and full ones may not, and no round shows that: what its callers say is short.

  across.py        on a cluster that runs, with vx on server 63 (AYW_RIG, AYW_STATE and AYW_NET as for three.sh). It can be
                   the THEN of three.sh, and takes no notice of what that says

It makes one network and a machine on each worker, and takes them away again. Each machine sends the other one 20 small
datagrams, 20 of the size that its own card takes at most, which may not be cut in parts, and 8 MiB over a connection. The
other one sends all of it back. Ends with 0 when all of it arrived, with 1 when not, and with 2 when it could not be asked."""
import json
from pathlib import Path
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from cluster import NO_ROOM
from virtax import Rig

DESK = 63
WORKERS = ("worker-2", "worker-3")
TIMES = 20
# In both machines: sends back what it gets.
BACK = """
import socket, threading
def packets():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(0, 10, 2)
        s.bind(("", 9401))
        while True:
            data, who = s.recvfrom(9000)
            s.sendto(data, who)
threading.Thread(target=packets, daemon=True).start()
with socket.create_server(("", 9402)) as door:
    while True:
        way = door.accept()[0]
        with way:
            while data := way.recv(1 << 16):
                way.sendall(data)
"""
# 10 is IP_MTU_DISCOVER, and 2 forbids to cut a packet in parts.
ASK = """
import json, os, socket, sys, threading, time
to, times = sys.argv[1], int(sys.argv[2])
card = int(open("/sys/class/net/eth0/mtu").read())
said = dict(card=card)
for name, size in ("small", 100), ("full", card):
    here = 0
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.setsockopt(0, 10, 2)
        s.settimeout(1)
        s.connect((to, 9401))
        for i in range(times):
            word = os.urandom(size - 28)
            try:
                s.send(word)
                here += s.recv(9000) == word
            except OSError:
                pass
    said[name] = here
begin = time.monotonic()
sent = os.urandom(8 << 20)
got = bytearray()
try:
    with socket.create_connection((to, 9402), 5) as s:
        s.settimeout(10)
        def say():
            try:
                s.sendall(sent)
                s.shutdown(socket.SHUT_WR)
            except OSError:
                pass
        mouth = threading.Thread(target=say, daemon=True)
        mouth.start()
        while data := s.recv(1 << 16):
            got += data
except OSError:
    pass
said.update(stream=bytes(got) == sent, back=len(got), seconds=round(time.monotonic() - begin, 1))
print(json.dumps(said))
"""
WHERE = """
import socket
with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
    s.connect(("10.64.0.1", 9))
    print(s.getsockname()[0])
"""


def inside(rig, machine, program, *words):
    said = rig.vx("machine", "exec", machine, "--no-terminal", "--", "python3", "-I", "-c", program, *words, timeout=90)
    return said.strip().splitlines()[-1]


def made(rig, kind, *args, command=()):
    return json.loads(rig.vx(kind, *args, "--label", "across=1", "--json", *command))["id"]


def until(rig, kind, ident, there, seconds=60):
    """Asks again and again. `vx` with --wait sometimes waits until its time is over, although the machine runs."""
    end = time.monotonic() + seconds
    while not there(json.loads(rig.vx(kind, "get", ident, "--json", timeout=10))):
        if time.monotonic() > end:
            raise TimeoutError(f"{kind} {ident} after {seconds} s")
        time.sleep(.3)


def tidy(rig):
    """Takes away all that has the label. An order whose answer did not come may have made something all the same."""
    for kind in "machine", "disk", "network":
        for row in json.loads(rig.vx(kind, "list", "--label", "across=1", "--json"))[kind + "s"]:
            if kind == "machine" and row["phase"] != "stopped":
                rig.vx("machine", "stop", row["id"], "--force")
                until(rig, "machine", row["id"], lambda now: now["phase"] == "stopped")
            rig.vx(kind, "remove", row["id"])


def placed(rig, *words, seconds=30):
    """A worker that is alive takes a machine only some seconds later. Until then virtax refuses, and has made nothing."""
    end = time.monotonic() + seconds
    while True:
        try:
            return made(rig, "machine", *words, command=("--", "python3", "-I", "-c", BACK))
        except RuntimeError as exc:
            if str(exc.__cause__) != NO_ROOM or time.monotonic() > end:
                raise
        time.sleep(1)


def asked(rig):
    net, machines, well = made(rig, "network", "create", "--name", "across"), [], True
    for i, worker in enumerate(WORKERS):
        disk = made(rig, "disk", "copy", rig.desk("cat python.disk").strip())
        until(rig, "disk", disk, lambda now: now["ready"] is True)
        machine = placed(rig, "create", disk, "--name", f"across-{i}", "--cpus", "1", "--memory", "256M",
                         "--net", "eth0=" + net, "--on", worker)
        until(rig, "machine", machine, lambda now: now["phase"] == "running")
        machines.append((worker, machine, inside(rig, machine, WHERE)))
    time.sleep(2)
    for (here, machine, _), (there, _, address) in (machines, machines[::-1]):
        said = json.loads(inside(rig, machine, ASK, address, str(TIMES)))
        good = said["small"] == said["full"] == TIMES and said["stream"]
        well = well and good
        print(f"{here} to {there} and back: {said['small']} of {TIMES} small packets, {said['full']} of {TIMES} full ones "
              f"({said['card']} bytes), {'all' if said['stream'] else said['back']} of 8 MiB in {said['seconds']} s: "
              f"{'ok' if good else 'NO'}", flush=True)
    return well


def main():
    rig, well = Rig(DESK), None
    try:
        tidy(rig)
        well = asked(rig)
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"it could not be asked: {exc}", file=sys.stderr)
    try:
        tidy(rig)
    except (RuntimeError, OSError, ValueError, subprocess.SubprocessError) as exc:
        print(f"something with the label across=1 is left behind: {exc}", file=sys.stderr)
        well = well and None
    if well is None:
        return 2
    print("a full packet from machine to machine arrives across two servers" if well else
          "A FULL PACKET FROM MACHINE TO MACHINE DOES NOT ARRIVE ACROSS TWO SERVERS, OR NOT EACH ONE")
    return 0 if well else 1


if __name__ == "__main__":
    raise SystemExit(main())
