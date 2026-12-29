#!/usr/bin/env python3
"""sleep.py <new folder> --server <n> --seed <n>: S503, by plan.md. A crash and its comeback, hibernation, a usual restart of the server, the wake, and one
more crash. It uses the row of tests/chain/chain.py and the callers and the count of tests/hundred/loop.py, both as they are."""
import argparse, gzip, json, os, subprocess, sys, time
from pathlib import Path
TREE = Path(os.environ["TREE"]) / "tests"
sys.path[:0] = [str(TREE / name) for name in ("chain", "hundred", "rounds/next", "rounds")]
import chain, loop as hundred  # noqa: E402
from elsewhere import Incomplete, now, on, reach  # noqa: E402
from loop import Caller, Count, Listener, Loss, utc  # noqa: E402

class After(Count):
    """The count of a connection after the wake: the same starts as before, and numbers that only grow. The machine counts all who ask in one row, so what one
    connection does not get has to have come to the other one. judge() looks at that, in the files. `base`: the last number before, for one that asks."""
    def __init__(self, who, up, looks, count, base=None):
        super().__init__(); self.who, self.up, self.looks, self.count, self.base, self.first = who, up, looks, count, base, None
    def take(self, number, line):
        if self.base is not None and not self.wrong and line.split(" ")[0].isdigit():
            its = int(line.split(" ")[0])
            if its <= max(self.count, self.base): self.wrong = f"the count {its} came after {max(self.count, self.base)}"; return
            self.first = self.first or its; self.count = its - 1
        super().take(number, line)

class Rest(chain.Row):
    def said(self, text): print(f"{utc()} {text}", flush=True); (self.folder / "steps.txt").open("a").write(f"{utc()} {text}\n")
    def run(self):
        super().run()  # the first crash and its comeback
        n, worker, old = self.n, self.facts["A"]["worker"], [self.caller, self.listener]
        own = self.caller.own; at = (self.caller.to); boot, self.watched = self.boot_of(n), []
        its = self.linuxes[-1]; self.said(f"after the comeback: {its['processors']} processors, {its['total_kb'] >> 10:,} MiB; the machine has {own.count:,} lines, up {own.up:.0f} s")
        begin = now(); code, answer = self.vx("machine", "hibernate", self.machine, "--wait", seconds=170, fails=True); took = (now() - begin) / 1e9
        self.said(f"hibernate: {code} after {took:.1f} s; phase {self.get()['phase']}")
        if code: raise Loss(f"hibernate: {answer[-300:]}")
        before = own.count, self.listener.own.count
        for one, base in (self.caller, own.count), (self.listener, None):
            with one.lock: one.own = After(own.who, one.own.up, one.own.looks, one.own.count, base)
        begin = now(); subprocess.run(reach(n, "systemctl reboot"), capture_output=True, timeout=60)
        self.until("another Linux", lambda: self.boot_of(n) != boot, 400); self.until("its worker runs again", lambda: self.health(worker) == "alive", 240)
        self.until("raise calls it protected", lambda: self.protected(n), 240)
        self.linuxes = []; its, _, _ = self.look(100)
        if " raise.boot=" in its["line"]: raise Loss("the server came up in a second Linux")
        self.said(f"restarted in the usual way after {(now() - begin) / 1e9:.1f} s: {its['processors']} processors, {its['total_kb'] >> 10:,} MiB, protected: yes; phase {self.get()['phase']}")
        begin = now(); code, answer = self.vx("machine", "wake", self.machine, "--wait", seconds=170, fails=True); took = (now() - begin) / 1e9
        self.said(f"wake: {code} after {took:.1f} s; phase {self.get()['phase']}")
        if code: raise Loss(f"wake: {answer[-300:]}")
        self.until("the machine is on its worker", lambda: self.on_worker(worker), 120); woke = now()
        after = self.folder / "after"; after.mkdir(); self.caller, self.listener = Caller(at, after), Listener(at, after)
        self.caller.own = After(own.who, own.up, own.looks, 0, own.count); self.listener.own = After(own.who, own.up, own.looks, 0)
        self.watched = [self.caller, self.listener]
        for one in self.watched: one.start()
        looks = own.looks; self.until("the machine answers and has looked at its memory twice", lambda: min(one.own.count for one in self.watched) > 5 and min(one.own.looks for one in self.watched) > looks + 1, 90)
        self.said(f"new connections: same start of the machine and of its program, count {before[0]:,} before and {self.caller.own.first:,} after, up {own.up:.0f} s before and {self.caller.own.up:.0f} s now, no wrong page")
        # A connection asks again by itself after pauses that double, up to two minutes. So it can take that long until an old one is heard.
        end, went = time.monotonic() + 150, {}
        while time.monotonic() < end and len(went) < 2:
            self.still()
            for one in old:
                if one.NAME not in went and one.at and one.at[-1] > woke: went[one.NAME] = (one.at[-1] - woke) / 1e9
            time.sleep(0.2)
        for one, was in zip(old, before):
            how = f"went on {went[one.NAME]:.1f} s after the wake" if one.NAME in went and not (one.ended or one.own.wrong) else f"did not go on: {one.ended or one.own.wrong or 'open, and silent for 150 s'}"
            self.said(f"the old connection that {one.NAME}: {how}")
        self.old, self.args.rounds = old, 1
        self.round(101, now(), chain.plan(self.args.seed, 2)[1][1])
        self.said("the second crash was held on the new connections")
        time.sleep(5)
        for one in old: self.said(f"the old connection that {one.NAME}, after the second crash: {one.ended or one.own.wrong or f'open, its last line {(now() - one.at[-1]) / 1e9:.1f} s ago'}")
    def end(self, lost):
        for one in getattr(self, "old", []): one.end()  # before the machine's file is read, so that no later line of theirs is missing in it
        return super().end(lost)

def judge(folder):
    """The machine's file has one start; each number of it came to one caller that asks, and to no two; each line that came is in the file as it came."""
    rows = gzip.open(folder / "numbers.txt.gz", "rt").read().splitlines(); starts = [r for r in rows if r.startswith("start ")]
    asked = [r for r in rows if not r.startswith(("start ", "say "))]; say = {r[4:] for r in rows if r.startswith("say ")}
    came = {}
    for name in ("asks", "listens"):
        for part in (folder, folder / "after"):
            its = [r.split(" ", 3) for r in (part / f"{name}.txt").read_text().splitlines()]
            came[("old " if part == folder else "new ") + name] = [r[3] for r in its if r[3][:1].isdigit()]
    asks = came["old asks"] + came["new asks"]; wrong = [f"{k}: {sum(int(x.split()[-1]) != 0 for x in v)} lines with wrong pages" for k, v in came.items() if any(int(x.split()[-1]) for x in v)]
    if len(starts) != 1: wrong.append(f"{len(starts)} starts")
    if [int(r.split()[0]) for r in asked] != list(range(1, len(asked) + 1)): wrong.append("the file's numbers are not in order")
    if len(set(asks)) != len(asks): wrong.append("a line came twice")
    lost = sorted(set(asked) - set(asks), key=lambda r: int(r.split()[0])); strange = set(asks) - set(asked)
    if strange: wrong.append(f"{len(strange)} lines came that are not in the file")
    # A line that was on its way when a connection was ended by this program is in the file and came to nobody: one for each that asks at most.
    if len(lost) > 2: wrong.append(f"{len(lost)} numbers of the file came to nobody, first {lost[0].split()[0]}")
    for name in ("old listens", "new listens"):
        n = [int(x.split()[0]) for x in came[name]]
        if n != list(range(1, len(n) + 1)): wrong.append(f"{name}: a line is missing or came twice")
        if set(came[name]) - say: wrong.append(f"{name}: lines that are not in the file")
    print(f"the machine's file: {len(starts)} start, {len(asked):,} numbers; lines that came: " + ", ".join(f"{k} {len(v):,}" for k, v in came.items()) + f"; numbers that came to nobody: {len(lost)}; " + ("; ".join(wrong) or "nothing wrong"))
    return not wrong

p = argparse.ArgumentParser(); p.add_argument("folder", type=Path); p.add_argument("--server", required=True); p.add_argument("--seed", type=int, required=True)
a = p.parse_args(); a.rounds, a.beacon, a.hours, a.what, a.planted, a.without = 1, None, None, "run", False, None; a.servers, a.desk = [a.server], a.server
os.umask(0o077); a.folder.mkdir(); rest, lost = Rest(a.folder, a), None
try: rest.run()
except (Loss, Incomplete, RuntimeError, ValueError, KeyError, IndexError, StopIteration, OSError, AttributeError, subprocess.SubprocessError) as error:
    lost = f"{type(error).__name__}: {error}"; print(f"{'LOST' if rest.crashed else 'NOT BEGUN'} at {utc()}: {lost}", flush=True); (a.folder / "stopped.txt").write_text(lost + "\n")
faults = rest.end(lost); print(faults or "no fault of the computer under it")
good = not lost and judge(a.folder)
print("S503:", "HELD" if good else "NOT HELD"); sys.exit(0 if good else 1)
