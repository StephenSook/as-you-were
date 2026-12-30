#!/usr/bin/env python3
"""capture.py <new folder> --server <n> --seed <n> --ms <when> [--kind worker] [--wait <s>]: S177, by plan.md. One crash of the row of tests/chain/chain.py while a point of its machine is taken."""
import argparse, json, os, re, shlex, subprocess, sys, time
from pathlib import Path
TREE = Path(os.environ["TREE"]) / "tests"
sys.path[:0] = [str(TREE / name) for name in ("chain", "hundred", "rounds/next", "rounds")]
import chain, loop as hundred  # noqa: E402
from elsewhere import Incomplete, now, on  # noqa: E402
from loop import utc  # noqa: E402

def its(text):
    """The JSON in what vx said: with `fails` its other words come along behind it."""
    return json.JSONDecoder().raw_decode(text[text.index("{"):])[0] if isinstance(text, str) else text

hundred.RUNS = re.compile(r"(\d+) ms machine \S+ (?:goes on|still waits for its disks|is back, and stands still as it did)")  # a machine whose point is taken stands still

ASK = "import socket; s = socket.create_connection(('127.0.0.1', 8080), 10); s.sendall(b'7\\n'); print(s.makefile().readline().strip())"

class Point(chain.Row):
    after = 0.0; good = []; me = None
    def said(self, text): print(f"{utc()} {text}", flush=True); (self.folder / "steps.txt").open("a").write(f"{utc()} {text}\n")
    def points(self):
        its = self.vx("point", "list"); its = its if isinstance(its, list) else its.get("points", its.get("items", [])); return [p for p in its if p]
    def crash(self, n, processor):
        reach = hundred.reach
        order = f"(/usr/local/bin/vx machine capture {self.machine} --name crash --json > /root/capture.txt 2>&1 &); sleep {self.after:.3f}; echo c >"
        hundred.reach = lambda n, words: reach(n, words.replace("echo c >", order) if "sysrq-trigger" in words else words)
        try: return super().crash(n, processor)
        finally: hundred.reach = reach
    def bare(self, point): return {k: v for k, v in point.items() if k not in ("inside", "id", "labels", "tags")}
    def ready(self, point, seconds):
        """Whether virtax says that the point is ready within this time, and what it says of the point then."""
        begin = time.monotonic()
        try: code, said = self.vx("point", "wait", point, seconds=seconds, fails=True)
        except subprocess.TimeoutExpired: code, said = None, ""
        its_point = self.vx("point", "get", point); self.said(f"point {point}: {'ready' if code == 0 else 'NOT READY'} after {time.monotonic() - begin:.1f} s, the wait ends with {code} {said[-200:] if code else ''}; {json.dumps(self.bare(its_point))[:600]}")
        return code == 0
    def starts(self, name, point, lines):
        """Whether a new machine goes on from the point, and with what in its memory. After the row: the judged machine is stopped then, or there is no room."""
        code, copy = self.vx("disk", "copy", self.vx("point", "get", point)["disks"][0]["disk"], fails=True)
        if code: return self.said(f"{name} {point}: no copy of its disk: {code} {copy[-200:]}")
        disk = its(copy)["id"]; self.until("the copy", lambda: self.vx("disk", "get", disk)["ready"], 60); net = self.vx("network", "create", "--name", "of-point")["id"]
        for _ in range(20):
            code, made = self.vx("machine", "create", disk, "--point", point, "--name", "from-point", "--net", f"eth0={net}", fails=True)
            if not (code and "no worker has room" in made): break
            time.sleep(3)
        if code: return self.said(f"{name} {point}: no machine from it: {code} {made[-200:]}")
        other = its(made)["id"]
        for _ in range(60):
            phase = self.vx("machine", "get", other)["phase"]
            if phase in ("running", "paused"): break
            time.sleep(1)
        if phase == "paused": self.vx("machine", "resume", other); self.said("it came paused, and was resumed")
        time.sleep(3); (self.folder / "ask.py").write_text(ASK)
        text = on(self.n, f"timeout 30 vx machine exec {other} --no-terminal -- python -c {shlex.quote(ASK)} 2>&1; true").strip()
        self.said(f"{name} {point}: a machine from it is {phase}, and its program answers: {text[:300]!r}; the judged machine is start {self.caller.own.who}, its caller had {lines} lines when the point was asked for"); self.vx("machine", "stop", other, fails=True); time.sleep(3)
    def round(self, number, due, drawn):
        Point.me = self
        for i in range(3):
            begin = now(); took = on(self.n, f"a=$(date +%s%N); vx machine capture {self.machine} --name calm-{i} --json > /root/calm.txt; b=$(date +%s%N); echo $(((b - a) / 1000)); p=$(jq -r .id /root/calm.txt); vx point wait $p > /dev/null; echo $(($(date +%s%N) - a)); echo $p").split(); time.sleep(1.5)
            self.said(f"without a crash: the command took {int(took[0]) / 1000:.1f} ms on the server, the point was ready after {int(took[1]) / 1e6:.0f} ms, the callers waited {self.caller.longest(begin, now())[0]:.0f} and {self.listener.longest(begin, now())[0]:.0f} ms, point {took[2]}")
        if self.ready(took[2], 60): self.good.append(("the point from before", took[2], self.caller.own.count))
        self.after = self.args.ms / 1000; before = {p["id"] for p in self.points()}; lines = self.caller.own.count; self.said(f"{len(before)} points are there")
        if self.args.kind == "panic":
            self.said(f"the panic is ordered {self.args.ms} ms after the command"); at = super().round(number, now(), drawn); self.said("the machine and both connections went on"); time.sleep(20)
        else:  # the control: virtax alone loses its worker at that moment, and no Linux crashes
            begin = now(); on(self.n, f"(vx machine capture {self.machine} --name crash --json > /root/capture.txt 2>&1 &); sleep {self.after:.3f}; systemctl kill -s KILL --kill-whom=main virtax-worker; sleep 1; systemctl start virtax-worker")
            time.sleep(30); self.said(f"the worker was killed {self.args.ms} ms after the command and runs again: {on(self.n, 'systemctl is-active virtax-worker').strip()}; the callers waited {self.caller.longest(begin, now())[0]:.0f} and {self.listener.longest(begin, now())[0]:.0f} ms")
        new = [p["id"] for p in self.points() if p["id"] not in before]; self.said(f"new points: {len(new)}; the command said: " + on(self.n, "head -c 300 /root/capture.txt 2>&1; true").strip()[:300]); self.said(f"the machine: phase {self.get()['phase']}")
        for point in new:
            if self.ready(point, self.args.wait): self.good.append(("the point of that moment", point, lines))
            else: code, words = self.vx("point", "remove", point, fails=True); self.said(f"it is removed: {code} {words[-200:] if code else ''}")
        begin = now(); code, words = self.vx("machine", "capture", self.machine, "--name", "after", fails=True); self.said(f"a new point after all that: {code} {'' if code == 0 else words[-200:]}")
        if code == 0 and self.ready(its(words)["id"], 60): self.good.append(("the point after", its(words)["id"], self.caller.own.count))
        if self.args.kind != "panic": raise Incomplete("the control has no crash, so the row is not judged")
        return at

p = argparse.ArgumentParser(); p.add_argument("folder", type=Path); p.add_argument("--server", required=True); p.add_argument("--seed", type=int, required=True); p.add_argument("--ms", type=int, required=True); p.add_argument("--kind", default="panic"); p.add_argument("--wait", type=int, default=60)
a = p.parse_args(); a.rounds, a.beacon, a.hours, a.what, a.planted, a.without = 1, None, None, "run", False, None; a.servers, a.desk = [a.server], a.server
os.umask(0o077); hundred.Loop = Point; code = hundred.run(a.folder, a)
if Point.good:
    Point.me.vx("machine", "stop", Point.me.machine, fails=True); time.sleep(5)
    for name, point, lines in Point.good: Point.me.starts(name, point, lines)
print(f"S177 {a.kind} {a.ms} ms: {'the machine HELD' if code == 0 else f'NOT HELD ({code})'}"); sys.exit(code)
