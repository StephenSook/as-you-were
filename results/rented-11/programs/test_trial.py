# SPDX-License-Identifier: Apache-2.0
"""trial.py without a server: do its own three looks say what they have to, and does the loop wait for a silence?"""
import os, re, sys, tempfile, types
from pathlib import Path
os.environ["ORDER"] = "1,0"
import trial

BOTH = "[    0.899112] ice 0000:01:00.1: DDP package already present on device: ICE\n[    0.903621] ice 0000:01:00.0: DDP package already present on device: ICE\n[    0.960521] ice 0000:01:00.0: DCB is enabled in the hardware\n[    0.979981] ice 0000:01:00.1: DCB is enabled in the hardware\n"
TURN = "[    8.667850] ice 0000:01:00.0: The DDP package was successfully loaded: ICE\n[    8.721456] ice 0000:01:00.0: DCB is enabled in the hardware\n[    8.813913] ice 0000:01:00.1: DDP package already present on device: ICE\n[    8.862686] ice 0000:01:00.1: DCB is enabled in the hardware\n"
OTHER = TURN.replace("00.0", "00.x").replace("00.1", "00.0").replace("00.x", "00.1")
SO = "== after crash 1, 7.0 s after the panic, 01:00:00 UTC\npossible 0-11\nALL SO\nthe checks ended with 0\n"
NOT = "== after crash 2, 7.0 s after the panic, 01:02:00 UTC\npossible 0-11\nNOT SO: something was ended on another processor than 0\nthe checks ended with 1\n"
LOG = ["[    0.034897] ..TIMER: vector=0x30 apic1=0 pin1=2", "[    0.081777] APIC: Stale ISR: 00000000,00020000", "[    0.029618] spurious 8259A interrupt: IRQ1.", "[    0.029587] No irq handler for 0.37",
       "[    0.485688] raise-first: the local APIC of processor 0 (xAPIC, version 0x81050010): no interrupt of the dead Linux was left in it", "[   31.807963] nvme nvme1: I/O tag 0 (1000) QID 10 timeout, completion polled"]
seen = re.search(r"grep -E '([^']+)'", trial.TIMER)[1]


def waits(asks, listens, ended=None):
    """How long the loop waits before it judges, in s, when the connections have these silences (ms) from these moments (s) on"""
    at = [0]
    def one(silences): return types.SimpleNamespace(ended=ended, longest=lambda begin, end: (max([ms for since, ms in silences if since * 10**9 <= at[0]], default=0), 0))
    it = types.SimpleNamespace(caller=one(asks), listener=one(listens)); mine = trial.now, trial.real.time.sleep, trial.real_crash
    trial.now, trial.real.time.sleep, trial.real_crash = lambda: at[0], lambda s: at.__setitem__(0, at[0] + int(s * 1e9)), lambda *_: (0, 0)
    try: trial.crash(it, "2", 3)
    finally: trial.now, trial.real.time.sleep, trial.real_crash = mine
    return at[0] / 1e9


def devices(kernel, checks):
    """What a crash is blamed for when the server left this log and this word. real.py writes the log itself, so it is not there before"""
    it = types.SimpleNamespace(folder=Path(tempfile.mkdtemp())); (it.folder / "checks.txt").write_text(checks); mine = trial.real_devices
    trial.real_devices = lambda self, number: (self.folder / f"after-{number}-kernel.txt").write_text(kernel) and []
    try: return trial.devices(it, 1)
    finally: trial.real_devices = mine


cases = [("a crash after which all is so", devices(TURN, SO), lambda w: w == []), ("one with an order that stood still and both ports at once", devices(BOTH + LOG[-1], SO), lambda w: len(w) == 2),
         ("both ports at the same time are told", trial.ports(BOTH), lambda w: w == ["the two ports of the card were started at the same time"]),
         ("the ports in turn are right", trial.ports(TURN), lambda w: w == []), ("in turn, the other one first", trial.ports(OTHER), lambda w: w == []),
         ("a log without the card", trial.ports("nothing\n"), lambda w: len(w) == 1), ("a log with one port only", trial.ports(TURN[:150]), lambda w: len(w) == 1),
         ("all is so after crash 1", trial.checked(SO, 1), lambda w: w == []), ("crash 2 has its own word", trial.checked(SO + NOT, 2), lambda w: len(w) == 1 and "another processor than 0" in w[0]),
         ("crash 1 is not blamed for crash 2", trial.checked(SO + NOT, 1), lambda w: w == []), ("no word on this crash", trial.checked(SO, 2), lambda w: len(w) == 1),
         ("a program that ended with 0 and did not say so", trial.checked(SO.replace("ALL SO\n", ""), 1), lambda w: len(w) == 1),
         ("a program that said so and did not end with 0", trial.checked(SO.replace("with 0", "with 2"), 1), lambda w: len(w) == 1),
         *((f"the log's line is kept: {line[15:50]}", re.search(seen, line), bool) for line in LOG), ("another line is not", re.search(seen, "[ 1.0] usb 1-1: new device"), lambda m: m is None),
         ("a drive's order that stood still", trial.STANDS.search(LOG[-1]), bool),
         ("the loop waits until both had their silence", waits([(1, 85), (2.5, 2029)], [(1, 101), (2.3, 1818)]), lambda s: 2.4 < s < 2.7), ("it waits no longer than 20 s", waits([(1, 85)], [(1, 101)]), lambda s: 20 <= s < 20.1),
         ("a short pause is no silence", waits([(1, 599)], [(1, 2000)]), lambda s: s >= 20), ("a connection that has ended is not waited for", waits([], [], "ConnectionResetError"), lambda s: s == 0)]
red = 0
for name, result, right in cases:
    fine = bool(right(result)); red += not fine; print("ok " if fine else "RED", name, "" if fine else result)
print(f"{len(cases)} cases, {red} RED"); sys.exit(bool(red))
