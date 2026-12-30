#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""What the loop says of a round when it looks at the moments that the round recorded, against a clock of its own: once as it judged in
rounds 1 to 8, and once with the wait for a silence that five.py has since then. The judge is the code of tests/hundred/loop.py itself.

  replay.py <folder of a round> ...    ends with 1 when the two do not say the same of a round"""
import json
import lzma
from pathlib import Path
import sys
import threading
import types

import five as ways

MS = 10**6


class Clock:
    """The moments of two connections, played against a clock of its own, and the loop's own judge of tests/hundred/loop.py"""
    def __init__(self, asks, listens, ended=None):
        self.at, self.it, self.panic = 0, ways.Way.__new__(ways.Way), 0
        it, clock = self.it, self
        class One:
            def __init__(self, moments): self.all = moments; self.ended = None
            at = property(lambda one: [m for m in one.all if m <= clock.at])
            def longest(self, begin, end):
                self.lock = threading.Lock(); seen = types.SimpleNamespace(lock=self.lock, at=self.at); return ways.hundred.Caller.longest(seen, begin, end)
        it.caller, it.listener = One(asks), One(listens); it.args = types.SimpleNamespace(way="write", what="run"); it.crashed = False
        if ended is not None: it.caller.ended = ended
        it.boot_of = lambda n: "b" if not it.crashed else (_ for _ in ()).throw(StopIteration)

    def judge(self, new):
        """What the loop says: the two silences in ms, or its word"""
        it, mine = self.it, (ways.now, ways.time.sleep, ways.hundred.now, ways.hundred.time.monotonic)
        def crash(n, processor):
            self.at += 20 * MS
            if new: it.noticed(self.panic)
            return self.panic, 0
        def still():
            if it.crashed and it.caller.ended: raise ways.Loss(f"the connection that asks ended: {it.caller.ended}")
        it.crash, it.watched, it.still = crash, [], still
        def sleep(s): self.at += int(s * 1e9)
        ways.now = ways.hundred.now = lambda: self.at; ways.time.sleep = sleep; ways.hundred.time.monotonic = lambda: self.at / 1e9
        class Judged(Exception): pass
        def boot_of(n):
            if it.crashed: raise Judged
            return "b"
        it.boot_of = boot_of; until = ways.hundred.Loop.until
        try: ways.hundred.Loop.falls(it, "2", 3)
        except Judged: return [round(one.longest(self.panic, self.at)[0]) for one in (it.caller, it.listener)]
        except ways.Loss as error: return f"Loss: {error}"
        finally: ways.now, ways.time.sleep, ways.hundred.now, ways.hundred.time.monotonic = mine


def judged(moments, new, ended=None):
    clock = Clock(*moments, ended=ended); return clock.judge(new), clock.at / 10**9


def moments(folder):
    """When each line of the two connections came, in ns from the first line of the death on the console."""
    text = lambda name: (folder / name).read_text() if (folder / name).exists() else lzma.open(folder / f"{name}.xz", "rt").read()
    first = int(text("panics.txt").split()[0])
    return [[int(row.split()[1]) - first for row in text(f"{name}.txt").splitlines() if len(row.split()) > 4] for name in ("asks", "listens")]


def main():
    differ = 0
    print(f"{'round':10} {'the round itself':>18}   {'as it judged until round 8':42}   with the wait for a silence")
    for folder in map(Path, sys.argv[1:]):
        rounds = folder / "rounds.jsonl"
        row = json.loads(rounds.read_text().splitlines()[0]) if rounds.exists() and rounds.read_text().strip() else None
        was = f"{row['silent_ms']} and {row['listener_silent_ms']} ms" if row else (folder / "stopped.txt").read_text().split(":")[0][:4]
        both = [judged(moments(folder), new) for new in (False, True)]
        said = [f"{one[0]} and {one[1]} ms" if isinstance(one, list) else one.replace("Loss: a crash that the callers did not notice: they waited", "LOST, not noticed:") for one, _ in both]
        ends = min(at[-1] for at in moments(folder))
        if said[1].startswith("Loss: the machine ") and ends < 10**10:  # The loop had stopped, so nothing more was recorded.
            seen = [max(((b - a, b) for a, b in zip(at, at[1:]) if b > 0))[0] / MS for at in moments(folder)]
            said[1] = f"noticed: {seen[0]:.0f} and {seen[1]:.0f} ms, and there the recording ends"
        differ += said[0] != said[1]
        print(f"{folder.name:10} {was:>18}   {said[0]:42}   {said[1]}{'' if said[0] == said[1] else '   <- ANOTHER WORD'}")
    print(f"{len(sys.argv) - 1} rounds, {differ} with another word")
    return bool(differ)


if __name__ == "__main__":
    sys.exit(main())
