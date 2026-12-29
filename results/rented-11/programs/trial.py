#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""One round of results/rented-11: one usual start of the server is behind it, both machines and the load, a crash on any processor, and
then one on processor 0. real.py as it is in results/rented-9, with these differences and nothing else:

 1. The processors are taken from ORDER, the wait is 5 s, and there are two crashes. At most twenty-four crashes in all (orders-trial.txt).
 2. First after each comeback, before anything else is asked: /proc/interrupts, the lines of the kernel's log about the timer, the
    interrupt controllers and the drives, checks-116.sh, and 5 s later /proc/interrupts once more. interrupts.txt, timer.txt and
    checks.txt have them.
 3. The look at 8 GiB takes 60 s after each crash, the last one too.
 4. A crash is not whole either when an order of a drive stood still, when checks-116.sh does not say that all is so, or when the
    kernel's log does not show that the two ports of the network card were started one after the other.
 5. The loop judges a crash only when each connection has had a silence of 600 ms or more, as five.py does since round 9 of
    results/rented-10."""
import os
import sys
from pathlib import Path

import real
from real import now, on, utc

ORDER = [int(one) for one in os.environ["ORDER"].split(",")]
INTERRUPTS = "cat /proc/interrupts"
TIMER = "dmesg | grep -E '[.][.]TIMER|Stale I[RS]R|lapic|LAPIC|No irq handler|IO-APIC|Completion-Wait|nvme.*timeout|completion polled|spurious|local APIC' || echo '(no line)'"
CHECKS = "bash /root/ayw-again/checks-116.sh; echo \"the checks ended with $?\""
real.ORDERS = Path(real.HERE) / "orders-trial.txt"
real.MOST["row"], real.LONGER, UNNOTICED = 24, 60, 20
real_falls, real_devices, real_crash = real.Real.falls, real.Real.devices, real.Real.crash
STANDS = real.re.compile(r"nvme.*timeout|completion polled", real.re.I)


def moment(self, number, before):
    real.time.sleep(1)
    return now() + 5 * 10**9, ORDER[number - 1]


def crash(self, n, processor):
    panic, begin = real_crash(self, n, processor)
    end = now() + UNNOTICED * 10**9
    while now() < end and any(one.longest(panic, now())[0] < real.hundred.NOTICED and not one.ended for one in (self.caller, self.listener)):
        real.time.sleep(0.05)
    return panic, begin


def falls(self, n, processor):
    seen = real_falls(self, n, processor)
    for name, order, wait in (("interrupts.txt", INTERRUPTS, 0), ("timer.txt", TIMER, 0), ("checks.txt", CHECKS, 0), ("interrupts.txt", INTERRUPTS, 5)):
        real.time.sleep(wait)
        said = self.until(f"the server says its {name}", lambda: on(n, order, 30), 60)
        self.notes(name, f"== after crash {len(self.rounds) + 1}, {(now() - seen[0]) / 1e9:.1f} s after the panic, {utc()} UTC\n{said}")
    return seen


def devices(self, number):
    back = real_devices(self, number)  # It writes the kernel's log first.
    kernel = (self.folder / f"after-{number}-kernel.txt").read_text()
    still = [f"the drives' orders stood still: {line.strip()}" for line in kernel.splitlines() if STANDS.search(line)]
    return back + still[:2] + checked((self.folder / "checks.txt").read_text(), number) + ports(kernel)


def checked(text, number):
    """What checks-116.sh said after this crash, when it was not that all is so."""
    said = [part.splitlines() for part in text.split("== after crash ") if part.startswith(f"{number},")]
    if len(said) == 1 and "ALL SO" in said[0] and "the checks ended with 0" in said[0]:
        return []
    return ["checks-116.sh did not say that all is so: " + ("; ".join(line for lines in said for line in lines if line.startswith("NOT "))[:300] or "no word")]


def ports(kernel):
    """Whether the card's two ports were started one after the other: the last step of one comes before the first line of the other."""
    first, last = {}, {}
    for when, port, said in real.re.findall(r"\[ *(\d+\.\d+)\] ice \S+\.(\d)[^:]*: (.*)", kernel):
        if "DDP package" in said:
            first.setdefault(port, float(when))
        if "DCB is enabled" in said:
            last.setdefault(port, float(when))
    if set(first) != {"0", "1"} or set(last) != {"0", "1"}:
        return ["the kernel's log does not show the start of both ports of the card"]
    return [] if last["0"] <= first["1"] or last["1"] <= first["0"] else ["the two ports of the card were started at the same time"]


real.Real.moment, real.Real.crash, real.Real.falls, real.Real.devices = moment, crash, falls, devices
if __name__ == "__main__":
    sys.exit(real.main())
