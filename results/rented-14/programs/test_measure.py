#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""measure.py with three played machines on this computer and a played reader of KVM's numbers. In BUSY of the first looks another machine is busy."""
import json
import os
from pathlib import Path
import re
import socketserver
import subprocess
import sys
import tempfile
import threading

HERE, cases, red = Path(__file__).resolve().parent, 0, 0
counts = {"11": 0, "22": 0, "33": 0}  # The exits of each played machine, by its number in KVM's folder
other = dict(busy=0, looks=0)


def case(name, result, right):
    global cases, red
    fine = bool(right(result) if callable(right) else result == right)
    cases, red = cases + 1, red + (not fine)
    print("ok " if fine else "RED", name, "" if fine else repr(result)[:700], flush=True)


class Machine(socketserver.StreamRequestHandler):
    def handle(self):
        while line := self.rfile.readline().split():
            counts[self.server.pid] += 1
            self.wfile.write(b".\n" if line == [b"."] else json.dumps([100000, 5] if line[0] == b"loop" else [1000] * int(float(line[1]))).encode() + b"\n")


class Reader(socketserver.StreamRequestHandler):
    """What exits.sh says. Every second question for all of them ends a look. In a busy one another machine has had a third as many exits as the one that is asked."""
    def handle(self):
        before, seen = None, 0
        while line := self.rfile.readline().decode().strip():
            if line == "all":
                seen += 1
                if seen % 2 == 0 and other["looks"] < other["busy"]:
                    grown = {p: counts[p] - before[p] for p in counts}
                    most = max(grown, key=grown.get)
                    counts[next(p for p in counts if p != most)] += grown[most] // 3
                    other["looks"] += 1
                before = dict(counts)
                said = "".join(f"{p} {n}\n" for p, n in counts.items())
            else:
                said = f"exits {counts[line] * 10**6}\npages_4k 7\n"
            self.wfile.write(f"{said}END\n".encode())


def served(handler, **more):
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), handler)
    server.daemon_threads = True
    server.__dict__.update(more)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server.server_address[1]


PORTS = {pid: served(Machine, pid=pid) for pid in counts}
READER = served(Reader)


def played(busy, turns=2):
    """What measure.py ends with, what it says, which machine has which number, and its rows."""
    other.update(busy=busy, looks=0)
    folder = Path(tempfile.mkdtemp()) / "out"
    pipe = f"{sys.executable} -c 'import socket, sys, threading, shutil\ns = socket.create_connection((\"127.0.0.1\", {READER}))\nthreading.Thread(target=lambda: [s.sendall(l.encode()) for l in sys.stdin] and s.shutdown(1), daemon=True).start()\n[print(l.decode(), end=\"\", flush=True) for l in s.makefile(\"rb\")]'"
    done = subprocess.run([sys.executable, "-I", HERE / "measure.py", folder, str(turns), pipe, *(f"P{p[0]}=127.0.0.1:{port}:?" for p, port in PORTS.items())], capture_output=True, text=True, timeout=120, env=os.environ | dict(SMALL="1", APART="0.1"))
    rows = [json.loads(line) for line in (folder / "rows.jsonl").read_text().splitlines()]
    return done.returncode, done.stdout + done.stderr, json.loads((folder / "who.json").read_text()) if (folder / "who.json").exists() else None, rows


RIGHT = {"P1": "11", "P2": "22", "P3": "33"}
code, said, who, rows = played(0)
case("each machine has its own monitor, and it says nothing of a second time", (code, who, "time" in said), (0, RIGHT, False))
case("two turns of three machines and seven things", (len(rows), len({(r["turn"], r["name"], r["what"]) for r in rows})), (42, 42))
code, said, who, rows = played(1)
case("not clear one time: it is written down, and the second time is taken", (code, who, len(re.findall(r"^P1, time 1: it is not clear", said, re.M)), said.count(", time ")), (0, RIGHT, 1, 1))
code, said, who, rows = played(4)
case("not clear four times: the fifth is taken", (code, who, said.count("it is not clear")), (0, RIGHT, 4))
code, said, who, rows = played(5)
case("not clear five times: it ends, before any turn", (code, who, len(rows), "P1: its monitor was not found in five times" in said), (1, None, 0, True))
print(f"{cases} cases, {red} RED")
sys.exit(bool(red))
