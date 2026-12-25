"""On the computer under the server: measure.py <folder> <turns> <what starts numbers.py on the server> <what starts traced.py>
<name=address:port:pid>...
In each turn every machine that is named does the same few things, one machine after the other. Before and after each thing all
numbers are read, and in each turn an empty loop runs on this computer, on the server and in the machine. One row for each thing,
nothing left out."""
import json
import pathlib
import socket
import subprocess
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).parent))
from server_numbers import loop  # noqa: E402 the same loop on all of them

folder, turns, on_server, below, *machines = sys.argv[1:]
WORK = [("rest", 2), ("start", 8), ("answer", 300), ("write", 60), ("loop", 2)]


class Reader:
    def __init__(self, command):
        self.of = subprocess.Popen(command, shell=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)

    def ask(self, line):
        self.of.stdin.write(f"{line}\n")
        said = self.of.stdout.readline()
        if not said:
            raise SystemExit(f"a reader ended: {self.of.args}")
        return json.loads(said)


class Machine:
    def __init__(self, words):
        self.name, rest = words.split("=")
        address, port, self.pid = rest.rsplit(":", 2)
        self.to = socket.create_connection((address, int(port)), 20)
        self.to.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.to.settimeout(180)
        self.back = self.to.makefile("rb")

    def ask(self, line):
        began = time.monotonic_ns()
        self.to.sendall(line.encode() + b"\n")
        said = self.back.readline()
        if not said:
            raise SystemExit(f"{self.name} has ended the connection")
        return said, time.monotonic_ns() - began

    def do(self, what, number):
        if what == "answer":
            return [self.ask(".")[1] for _ in range(number)]
        return json.loads(self.ask(f"{what} {number}")[0])


server, runner, all_ = Reader(on_server), Reader(below), [Machine(m) for m in machines]
pathlib.Path(folder).mkdir()
for machine in all_:
    for what in "start 3", "write 10":
        machine.ask(what)
    for _ in range(100):
        machine.ask(".")
with open(f"{folder}/rows.jsonl", "x", buffering=1) as rows:
    for turn in range(int(turns)):
        for machine in all_ if turn % 2 == 0 else reversed(all_):
            loops = {"runner": loop(), "server": server.ask("loop")["loop_ns"]}
            for what, number in WORK:
                before = server.ask(machine.pid), runner.ask("")
                began = time.monotonic_ns()
                said = machine.do(what, number)
                took = time.monotonic_ns() - began
                after = runner.ask(""), server.ask(machine.pid)
                rows.write(json.dumps({
                    "turn": turn, "name": machine.name, "what": what, "took_ns": took, "said": said, "loops": loops,
                    "pages": {k: v for k, v in after[1].items() if k.startswith("pages_")},
                    "server": {k: v - before[0].get(k, 0) for k, v in after[1].items() if v != before[0].get(k, 0)},
                    "runner": {k: v - before[1].get(k, 0) for k, v in after[0].items() if v != before[1].get(k, 0)}}) + "\n")
