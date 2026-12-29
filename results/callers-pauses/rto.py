#!/usr/bin/env python3
"""rto.py <new folder> --server <n> --seed <n> --crashes <n> [--cap <ms>]: S143, by plan.md. A row of tests/chain/chain.py, with 16 more callers at a second machine."""
import argparse, json, os, random, re, secrets, socket, subprocess, sys, threading, time
from pathlib import Path
TREE = Path(os.environ["TREE"]) / "tests"
sys.path[:0] = [str(TREE / name) for name in ("chain", "hundred", "rounds/next", "rounds")]
import chain, loop as hundred  # noqa: E402
from elsewhere import now  # noqa: E402
from loop import utc  # noqa: E402
RTO_MAX, RTO_MIN, THIN, SETTING = 44, 45, 16, Path("/proc/sys/net/ipv4/tcp_rto_max_ms")
KINDS = dict(usual=(120000, 0), capped=(1000, 0), thin=(120000, 1), both=(1000, 1)); SHORTEST = 200, 170, 140, 120
chain.PAUSES = 25, 35  # s between two crashes

class Cable(threading.Thread):
    """Loses everything that goes to the server from just before its panic until a drawn moment after it, as the card of a real server does until its driver is
    there. A virtual server's cable keeps up to a thousand packets instead, and hands them over when its Linux is back. It is done behind the bridge, so the
    caller's Linux does not hear of it."""
    def __init__(self, n, away): super().__init__(daemon=True); self.name_, self.away, self.off, self.back, self.lost = f"ayw{os.environ['AYW_NET']}-{n}", away, None, None, ""
    def tc(self, *words): return subprocess.run(["tc", *words], capture_output=True, text=True, check=True, timeout=10).stdout
    def run(self):
        time.sleep(0.8); self.tc("qdisc", "replace", "dev", self.name_, "root", "netem", "loss", "100%", "limit", "10000"); self.off = now()
        time.sleep(self.away); self.lost = self.tc("-s", "qdisc", "show", "dev", self.name_); self.back = now(); self.tc("qdisc", "del", "dev", self.name_, "root")

class Asker(threading.Thread):
    """Asks one question at a time over one connection, as the judged caller does, and keeps when each answer came."""
    def __init__(self, at, kind, shortest):
        super().__init__(daemon=True); self.kind, self.shortest, self.at, self.ended, self.starts, self.wrong = kind, shortest, [], None, set(), 0; self.over = threading.Event()
        self.s = s = socket.socket(); most, thin = KINDS[kind]
        s.setsockopt(6, RTO_MAX, most); s.setsockopt(6, THIN, thin); s.setsockopt(6, RTO_MIN, shortest * 1000); s.settimeout(400); s.connect(at); s.setsockopt(6, socket.TCP_NODELAY, 1)
        self.has = s.getsockopt(6, RTO_MAX), s.getsockopt(6, THIN), s.getsockopt(6, RTO_MIN); assert self.has == (most, thin, shortest * 1000), self.has; self.port = s.getsockname()[1]
    def run(self):
        try:
            with self.s.makefile("rb") as f:
                n = 0
                while not self.over.is_set():
                    n += 1; self.s.sendall(b"%d\n" % n); w = f.readline().decode().split()
                    if len(w) < 7: raise ConnectionError("closed by the other side")
                    self.at.append(now()); self.starts.add((w[2], w[3])); self.wrong += w[-1] != "0"; time.sleep(0.05)
        except OSError as error: self.ended = f"{type(error).__name__}: {error}"
    def first_after(self, moment): return next(((t - moment) / 1e6 for t in self.at[:] if t > moment), 1e6)
    def longest(self, begin):
        at = [t for t in self.at[:] if t >= begin]; return max(((b - a) / 1e6 for a, b in zip(at, at[1:])), default=0)

class Row(chain.Row):
    def said(self, text): print(f"{utc()} {text}", flush=True)
    def make(self, worker):
        super().make(worker); name = f"others-{secrets.token_hex(4)}"
        disk = self.vx("disk", "copy", chain.on(self.desk, "cat python.disk").strip(), "--name", name)["id"]; self.until("its disk", lambda: self.vx("disk", "get", disk)["ready"], 120)
        net = self.vx("network", "create", "--name", name)["id"]
        other = self.vx("machine", "create", disk, "--name", name, "--cpus", "1", "--memory", "256M", "--net", f"eth0={net}", "--on", worker, "--", "python", "-I", "-c", (TREE / "hundred/machine.py").read_text(), "/numbers", "8080")["id"]
        port = self.vx("port", "allocate", "ports", "tcp", "--to", f"{other}:eth0:8080"); at = port["address"], int(port["port"])
        self.until("the second machine's port is open", lambda: socket.create_connection(at, 2).close() is None, 120)
        self.others = [Asker(at, kind, shortest) for shortest in SHORTEST for kind in KINDS]; here = self.others[0].s.getsockname()[0]
        self.packets = hundred.Capture(self.folder / "others.pcap", now(), here, [one.port for one in self.others])
        for one in self.others: one.start()
        (self.folder / "others.json").write_text(json.dumps([dict(kind=one.kind, shortest_ms=one.shortest, port=one.port, has=one.has) for one in self.others]) + "\n"); time.sleep(3)
        self.said(f"{len(self.others)} more callers ask; the namespace has tcp_rto_max_ms {SETTING.read_text().strip()}")
    def crash(self, n, processor):
        """As the row does it, but the panic waits 1 s on the server for its order's way there, and in that second the cable is taken off."""
        reach = hundred.reach; self.cable = Cable(n, random.Random(f"{self.args.seed} {len(self.rounds)}").uniform(3.8, 5.8))
        def slow(n, words):
            if "sysrq-trigger" not in words: return reach(n, words)
            self.cable.start(); return reach(n, words.replace("echo c >", "sleep 1; echo c >"))
        hundred.reach = slow
        try: return super().crash(n, processor)
        finally: hundred.reach = reach
    def round(self, number, due, drawn):
        begin = now(); its = super().round(number, due, drawn); self.cable.join(); time.sleep(3); lost = re.search(r"dropped (\d+)", self.cable.lost)
        judged = next(((t - self.cable.back) / 1e6 for t in self.caller.at[:] if t > self.cable.back), 1e6); waits = [dict(crash=number, kind=one.kind, shortest_ms=one.shortest, silent_ms=round(one.longest(begin)), after_cable_ms=round(one.first_after(self.cable.back)), ended=one.ended, starts=len(one.starts), wrong=one.wrong) for one in self.others]
        with (self.folder / "others.jsonl").open("a") as out: out.writelines(json.dumps(one) + "\n" for one in waits)
        self.said(f"crash {number}: the cable was off for {(self.cable.back - self.cable.off) / 1e9:.3f} s and lost {lost[1]} packets; the judged caller heard again {judged:.0f} ms after it was back, the others: " + "; ".join(f"{kind} {' '.join(str(one['after_cable_ms']) for one in waits if one['kind'] == kind)}" for kind in KINDS) + "".join(f"; {one['kind']} ENDED {one['ended']}" for one in waits if one["ended"])); return its

p = argparse.ArgumentParser(); p.add_argument("folder", type=Path); p.add_argument("--server", required=True); p.add_argument("--seed", type=int, required=True); p.add_argument("--crashes", type=int, required=True); p.add_argument("--cap", type=int)
a = p.parse_args(); a.rounds, a.beacon, a.hours, a.what, a.planted, a.without = a.crashes, None, None, "run", False, None; a.servers, a.desk = [a.server], a.server
assert os.readlink("/proc/self/ns/net") != os.readlink("/proc/1/ns/net"), "only in the test network's own namespace, never on the lab's network"
os.umask(0o077); hundred.Loop = Row; was = SETTING.read_text()
try:
    if a.cap: SETTING.write_text(f"{a.cap}\n")
    code = hundred.run(a.folder, a)
finally: SETTING.write_text(was)
print(f"S143 cap {a.cap}: {'HELD' if code == 0 else f'NOT HELD ({code})'}; the namespace has {SETTING.read_text().strip()} again"); sys.exit(code)
