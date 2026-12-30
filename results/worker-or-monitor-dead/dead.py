#!/usr/bin/env python3
"""dead.py <new folder> --server <n> --seed <n> --kind worker|monitor|monitor-first: S464, by plan.md. One crash of the row of tests/chain/chain.py, with something dead before it."""
import argparse, json, os, subprocess, sys, time
from pathlib import Path
TREE = Path(os.environ["TREE"]) / "tests"
sys.path[:0] = [str(TREE / name) for name in ("chain", "hundred", "rounds/next", "rounds")]
import chain, loop as hundred  # noqa: E402
from elsewhere import Incomplete, now, on  # noqa: E402
from loop import Loss, utc  # noqa: E402

def its(text):
    """The JSON in what vx said: with `fails` its other words come along behind it."""
    return json.JSONDecoder().raw_decode(text[text.index("{"):])[0] if isinstance(text, str) else text

class Dead(chain.Row):
    other = None
    def said(self, text): print(f"{utc()} {text}", flush=True); (self.folder / "steps.txt").open("a").write(f"{utc()} {text}\n")
    def status_says(self, when):
        text = on(self.n, "/usr/lib/raise/raise status 2>&1; echo code $?; vx machine list 2>&1 | head -5", 60); (self.folder / f"status-{when}.txt").write_text(text)
        self.said(f"raise status {when}: " + " | ".join(l for l in text.splitlines() if l.startswith(("protected against a crash", "NOT", "not ", "this server keeps", "code", "comebacks", "machine", "note: machine")))[:600])
    def second(self):
        disk = self.vx("disk", "copy", on(self.desk, "cat python.disk").strip())["id"]; self.until("its disk", lambda: self.vx("disk", "get", disk)["ready"], 120)
        self.other = self.vx("machine", "create", disk, "--name", "other", "--cpus", "1", "--memory", "256M", "--", "sleep", "infinity")["id"]
        self.until("the other machine runs", lambda: self.vx("machine", "get", self.other)["phase"] == "running", 120); time.sleep(5)
        self.pid = on(self.n, f"for p in $(pgrep -x virtax-vmm); do tr '\\0' ' ' < /proc/$p/cmdline | grep -q {self.other} && echo $p; ls -l /proc/$p/fd 2>/dev/null | grep -q {self.other} && echo $p; done | sort -u | head -1; ls /run/virtax/vmm | head").splitlines()
        self.said(f"the other machine {self.other}, its monitor: {self.pid}"); self.pid = int(self.pid[0])
    def crash(self, n, processor):
        if self.args.kind in ("monitor", "monitor-100ms"):  # in one command with the panic, on the server itself
            hundred_reach = hundred.reach
            hundred.reach = lambda n, words: hundred_reach(n, words.replace("echo c >", f"kill -9 {self.pid}; {'sleep 0.1; pgrep -c virtax-vmm > /root/monitors-left; sync /root/monitors-left; ' if self.args.kind == 'monitor-100ms' else ''}echo c >") if "sysrq-trigger" in words else words)
            try: return super().crash(n, processor)
            finally: hundred.reach = hundred_reach
        return super().crash(n, processor)
    def round(self, number, due, drawn):
        if self.args.kind != "worker": self.second()
        self.status_says("before")
        if self.args.kind == "worker":
            self.said(on(self.n, "systemctl kill -s KILL --kill-whom=main virtax-worker; systemctl stop virtax-worker; sleep 5; systemctl is-active virtax-worker virtax-storage; pgrep -c virtax-vmm; true").replace("\n", " "))
            self.status_says("with it dead")
        if self.args.kind == "monitor-first":
            self.said(on(self.n, f"kill -9 {self.pid}; sleep 20; vx machine get {self.other} --json | jq -r .phase; pgrep -c virtax-vmm").replace("\n", " ")); self.status_says("with it dead")
        asked, first = self.loaded, []
        def loaded():  # the crash is ordered also when the server says that it is not protected: that is what is looked at here
            said, there, up = asked()
            if not first: first.append(there); self.said(f"raise loaded before the crash: {'yes' if there else 'NO: ' + ' '.join(said)[:300]}"); return said, True, up
            return said, there, up
        self.loaded = loaded; at = super().round(number, now(), drawn); self.said("the judged machine and both connections went on"); time.sleep(10); self.status_says("after")
        if self.args.kind == "monitor-100ms": self.said("monitors left when the panic was ordered (3 with it dead, 4 with it alive): " + on(self.n, "cat /root/monitors-left 2>&1; true").strip())
        if self.other: its_other = self.vx("machine", "get", self.other); self.said(f"the other machine: phase {its_other['phase']}, monitors on the server: {on(self.n, 'pgrep -c virtax-vmm; true').strip()}, its uptime inside: {on(self.n, f'timeout 20 vx machine exec {self.other} --no-terminal -- cat /proc/uptime 2>&1; true').strip()[:120]}")
        (self.folder / "steps-of-the-second-linux.txt").write_text(on(self.n, "cat /run/raise/steps.txt; jq -c . /keep/raise/went.json; tail -n 1 /keep/raise/wakes.jsonl"))
        disk = self.vx("disk", "copy", on(self.desk, "cat python.disk").strip())["id"]; self.until("a new disk", lambda: self.vx("disk", "get", disk)["ready"], 120)
        for _ in range(6):  # a worker that has just come back counts its room anew
            code, made = self.vx("machine", "create", disk, "--cpus", "1", "--memory", "128M", "--json", "--", "sh", "-c", "sleep 100000", fails=True)
            if code == 0: break
            time.sleep(10)
        if code: self.said(f"a new machine was not made in a minute: {str(made)[-200:]}"); return at
        new = its(made)["id"]; self.until("a new machine runs", lambda: self.vx("machine", "get", new)["phase"] == "running", 120)
        self.said("a new machine was made and runs"); return at

p = argparse.ArgumentParser(); p.add_argument("folder", type=Path); p.add_argument("--server", required=True); p.add_argument("--seed", type=int, required=True); p.add_argument("--kind", required=True)
a = p.parse_args(); a.rounds, a.beacon, a.hours, a.what, a.planted, a.without = 1, None, None, "run", False, None; a.servers, a.desk = [a.server], a.server
os.umask(0o077); hundred.Loop = Dead; code = hundred.run(a.folder, a); print(f"S464 {a.kind}: {'the judged machine HELD' if code == 0 else f'NOT HELD ({code})'}"); sys.exit(code)
