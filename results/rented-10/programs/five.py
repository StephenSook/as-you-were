#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""One crash of a real server that dies in another way than by the kernel's magic key: real.py of results/rented-9, with a module of its own.

  five.py oops|irq|vcpu|lockup|write <new folder> --caller <address> --last <seconds since 1970> --beacon <folder>

The server was started since its last crash. The module die.ko lies in /root/ayw-die on it, and its SHA-256 is in DIE beside this file.
All is as in one crash of a row there: both machines, their three connections, the draw from the beacon, the watchdog, the mark on the
console, and all that is read afterwards. What is other here, and nothing else:

 1. The panic is not ordered with the magic key: insmod loads die.ko on the drawn processor, and that kills the server. For `vcpu` the
    drawn number picks one of the threads that run a processor of a machine, and insmod runs where Linux puts it. For `write` the server
    dies on the processor that gives the write to the drive.
 2. The first line of the death has to be the one of this way, and for `lockup` it may take 90 s and not 20. An Oops and a BUG go into the
    second Linux at the end of their own text. The line "Kernel panic - not syncing" never comes then, so for these two the moment of the
    crash is the line with which their text begins.
 3. When the server dies in another way, the first line of an Oops, a BUG or a panic is the moment. "Did not die within 90 s", "the order
    did not arrive" and "the module was not loaded" are said only when the same Linux still runs, both connections of the asked machine
    give new lines and the loaded machine confirms more. A server that stands still, is gone or has started anew is a loss.
 4. What the console said from the order on is kept in way.txt, and a word is written on whether the server died in this way: every line
    that WAYS names has to be there and none that it excludes. A round that died in another way says so. It is no loss by itself."""
import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import time

from as_way import FIRST, USUAL
import real
from real import Incomplete, Loss, hundred, now, on, reach, utc

HERE = Path(__file__).resolve().parent
AT, LEAST = "/root/ayw-die/die.ko", 16  # LEAST: so many other writes at least are on their way when `write` ends the server
# What comes after the first words of the death, what else has to be on the console, and what may not be there.
WAYS = dict(
    oops=(", address: 0000000000000008", (r"die: oops: on processor \d+, in insmod", r"Oops: ", r"Comm: insmod"), (r"<IRQ>", USUAL)),
    irq=(r"\S*die\.c:\d+!", (r"die: irq: in the hard interrupt of a timer: yes", r"Oops: invalid opcode", r"<IRQ>", r"in_interrupt_of_a_timer"), (USUAL,)),
    vcpu=(": die: in the thread of a machine", (r"die: vcpu: an interrupt took processor \d+ out of a machine, in its thread .+ \(\d+\)", r"<IRQ>", r"out_of_a_machine"), ()),
    lockup=(": Hard LOCKUP", (r"die: lockup: on processor \d+, in insmod", r"hard LOCKUP on cpu \d+", r"Comm: insmod"), ()),
    write=(": die: right before a write", (r"die: write: \d+ bytes go to \S+ at sector \d+ next, and \d+ other writes are under way", r"handed_over"), ()))
OTHER = re.compile(rf"(?:(?<!end ){USUAL}|Oops: |kernel BUG at ).*(?=\r?\n)")
MOST, DIES = 25, 90  # crashes by this plan, and s until it has to be dead
UNNOTICED = 20  # s that the loop waits for a silence. Added after round 8, see before-round-9.md


class Way(real.Real):
    def goes_on(self, n):
        """Is it still the Linux of before the order, and do both machines still work on all three connections?"""
        begin, since = now(), self.confirmed()
        try:
            if self.boot_of(n) != self.boot_before:
                return False
            self.until("the three connections go on", lambda: all(one.at[-1] > begin for one in self.watched) and self.asks.poll() is None and self.confirmed()[0] > since[0], 20)
        except (Loss, RuntimeError, OSError, subprocess.SubprocessError):
            return False
        return True

    def nothing_came(self, n, why):
        """No line of a death. The order is written down as one that came to nothing, or this is a loss."""
        if not self.goes_on(n):
            raise Loss(f"no line of a death came, and the server or a machine does not go on as before ({why})")
        with real.ORDERS.open("a") as file:
            file.write(f"{time.strftime('%FT%TZ', time.gmtime())} the order before this line came to nothing: {why}\n")
        raise Loss(f"NOT CRASHED: {why}")

    def words(self, drawn):
        """What insmod is told beside the way. Asked before anything is ordered."""
        way = self.args.way
        if way == "vcpu":
            rows = on(self.n, "for p in $(pidof virtax-vmm); do for t in /proc/$p/task/*; do echo \"${t##*/} $(cat $t/comm)\"; done; done", 30).splitlines()
            threads = sorted(int(row.split()[0]) for row in rows if re.search(r"^\d+ .*cpu", row))
            if len(threads) != 4:
                raise Incomplete(f"four threads for the processors of two machines were expected, and there are: {rows}")
            return f"way=vcpu pid={threads[drawn % 4]}"
        return f"way={way}" + (f" least={LEAST}" if way == "write" else "")

    def order(self, processor):
        where = "" if self.args.way == "vcpu" else f"taskset -c {processor} "
        return f"{where}insmod {AT} {self.told}"

    def round(self, number, due, drawn):
        if on(self.n, f"sha256sum < {AT}", 30).split()[0] != (HERE / "DIE").read_text().strip():
            raise Incomplete("another module lies on the server")
        self.told, self.boot_before = self.words(drawn), self.boot_of(self.n)
        return super().round(number, due, drawn)

    def crash(self, n, processor):
        """As in tests/hundred/loop.py, with the order and the line of this way."""
        want, order = first_line(self.args.way), self.order(processor)
        begin, panic, given, still, gone = self.ends(n), now(), now(), None, None
        self.said_from = begin
        self.notes("way.txt", f"{utc()} UTC, the order: {order}")
        program = subprocess.Popen(["timeout", "100", *reach(n, order)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            while True:
                look = now()
                said = self.console(n, begin).decode(errors="replace").replace("\0", "")
                if still is None and f"die: {self.args.way}: " in said:
                    still = look
                if found := re.search(want + r"(?=\r?\n)", said) or OTHER.search(said):
                    break
                panic = look
                if program.poll() and "die: " not in said:  # It ended with an error, and the module said nothing.
                    gone = gone or look  # The console can be a moment behind.
                    if look - gone > 5 * 10**9 and self.goes_on(n):
                        self.nothing_came(n, "the order did not arrive" if program.returncode == 255 else "the module was not loaded")
                if look - given > DIES * 10**9:
                    self.nothing_came(n, "did not die within 90 s")
        finally:
            program.terminate()
            program.wait()
        self.meta["died"] = dict(way=self.args.way, order=order, line=found[0].strip(), after_the_order_s=round((panic - given) / 1e9, 1),
                                 after_the_modules_line_s=still and round((panic - still) / 1e9, 1))
        if not re.fullmatch(want, found[0]):
            self.notes("way.txt", f"ANOTHER END: {found[0].strip()}")
        self.noticed(panic)
        return panic, begin

    def noticed(self, panic):
        """The loop takes the longest silence that it has seen one second after the first line of the death. But a dying Linux can still
        answer for half a second after that line, while it writes the rest, and then the silence has only begun. So the loop judges only
        when each connection has had one of 600 ms or more, or has ended, or after 20 s without one."""
        end = now() + UNNOTICED * 10**9
        while now() < end and any(one.longest(panic, now())[0] < hundred.NOTICED and not one.ended for one in (self.caller, self.listener)):
            time.sleep(0.05)

    def end(self, lost):
        faults = super().end(lost)
        if self.crashed and hasattr(self, "said_from"):
            said = self.console(self.n, self.said_from).decode(errors="replace").replace("\0", "")
            last = said.find("Linux version ")
            said = said if last < 0 else said[:last]
            self.notes("way.txt", said)
            word = this_way(self.args.way, said)
            (self.folder / "way-word.txt").write_text(word + "\n")
            print(word, flush=True)
        return faults


def first_line(way):
    return re.escape(FIRST[way]) + WAYS[way][0]


def this_way(way, said):
    """Whether the console shows that the server died in this way."""
    _, has, not_ = WAYS[way]
    missing = [one for one in has if not re.search(one, said)]
    if not re.search(first_line(way) + r"\r?\n", said):
        missing.insert(0, first_line(way))
    more = [one for one in not_ if re.search(one, said)]
    return f"THIS WAY: {way}" if not missing and not more else f"NOT THIS WAY: {way}, missing {missing}, and there although it may not be {more}"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("way", choices=WAYS)
    p.add_argument("folder", type=Path)
    p.add_argument("--server", default="2")
    p.add_argument("--caller", required=True)
    p.add_argument("--last", type=int, required=True)
    p.add_argument("--beacon", type=Path, required=True)
    args = p.parse_args()
    if not 0 < args.last <= LAST:
        p.error(f"the last second is {LAST} at most")
    real.elsewhere.caller(args.caller)
    nothing = real.ORDERS.read_text().count(" came to nothing: ") if real.ORDERS.exists() else 0
    real.MOST["ways"], real.LONGER = MOST + nothing, real.LOOKS_FOR
    args.part, args.rounds, args.what, args.without, args.seed, args.hours = "ways", 1, "run", "second", None, None
    args.servers, args.desk = [args.server], args.server
    os.umask(0o077)
    hundred.Loop = Way
    return hundred.run(args.folder, args)


LAST = 1798747200  # 31 December 2026, 20:00 UTC
if __name__ == "__main__":
    sys.exit(main())
