#!/usr/bin/env python3
"""Does count.py see what is wrong? It gets one round that is right, and the same one with one thing changed each time."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True  # still.sh copies every file that lies here
import lists  # noqa: E402

LIST = (HERE.parents[2] / "raise/image/devices").read_text().splitlines()
DEVICES = len([name for name in LIST if name[:1] not in ("", "#")])
PANIC = "[   14.9] Kernel panic - not syncing: planted by a test, on processor 1\n"
OOPS = (
    "[   14.9] planted by a test: a wrong write in an interrupt, on processor 1\n"
    "[   14.9] BUG: kernel NULL pointer dereference, address: 0000000000000000\n"
    "[   14.9] Oops: Oops: 0002 [#1] SMP NOPTI\n"
)
LINE = "look: my line is elfcorehdr=0x1f000000 memmap=1M$0x10 memmap=1M!0x20 maxcpus=1 panic=-1 raise.still=1@0x10 raise.boot=b1\n"
LOOK = (
    "look: the machines would go on now\n"
    + LINE
    + "look: the copy of the crash path's room has 16777216 bytes, mode 600, and the number of this crash: 1, the room itself: 0\n"
    f"look: {DEVICES} devices of machines work\n"
    "look: the region of kept memory is there again, with 64 of 64 pages as they were, and 0 of 0 older ones\n"
    "look: marked pages whole: kept 1000, of the dead Linux 1000\n"
    "look: 0 of 917210 pages changed, first 0; own marked pages whole 1000; a deaf processor counted 0\n"
)
OWN = "raise-first: the server's own system starts beside the machines\n"
DUMP = "[   14.0] kdump-tools[315]:  * kdump-tools: saved vmcore in /var/crash/1\n[   14.1] reboot: Restarting system\n"
SECOND = "a=1 raise.still=1@0x1\n-r-------- 1 root root 1 Dec 23 19:17 /proc/vmcore\ndegraded\nmasked\n"
USUAL = "a=1\nls: cannot access '/proc/vmcore': No such file or directory\nrunning\nenabled\n"
WATCHED = "a=1 raise.still=1@0x1\ni6300ESB timer\nRebootWatchdogUSec=2min\n"
STAYED, AWAY = "up for 731 s, the same Linux\n", "up for 20 s, another Linux\n"
FOUND = {"regions": 1, "layers": 1, "bytes": 262144}
KHZ = 3_792_854
WAKE = {"keeps": "machines", "went_on": True, "reasons": [], "processors": 4, "asleep": 0, "counter_khz": KHZ, "after_ms": 900, "utc": 5, "differences": [], "found": FOUND}
# The second crash of two: what was kept over the first one is there again too.
BOTH = {**WAKE, "found": {"regions": 2, "layers": 2, "bytes": 524288}}
LOOK2 = LOOK.replace("0 of 0 older", "1 of 1 older") + "look: my image is grow-1\n"
# Who loaded the image of that crash, what was written down of it then and just before the crash, and what the kernel held.
OWN_LOAD = "grow", "{sum of the one}", "{sum of the one}", "loaded: as written down\nends with 0\n"
TAKEN = "raise-first: the copy of the crash path's room is taken away\n"
LAYOUT = "the kept memory is not used again: 8 bytes at 0x10 are not used: the kernel that crashed had it laid out in another way"
UNUSED = "virtax's module found nothing of the dead Linux in the kept memory"
STRANGER = "0000:00:06.0 (1234:11e8) may write into memory and is not on the list"
STUCK = "[    0.9] planted: 0000:00:05.0 stays on the bus\n"
STAYS = "card 0000:00:05.0 (1b36:0010) does not leave the bus"
DEVICE = "there is no /dev/vhost-net, which machines need"


OTHER_BOOT = "the disks in /keep/storage were kept by boot another-boot, and boot b1 crashed"
OLD = """table before the crash 0x1f000000
card 0000:00:04.0 driver none
bus after the first program: 0
old: first
0x1f000000 2097152 table of devices
0x2000000 8192 ring of commands
0x2002000 8192 log of events
0x3000000 4096 page tables of 0000:00:04.0
4 areas with 2117632 bytes
old: whole
bus given back: 1
old: second
card 0000:00:04.0 (8086:10d3) has no driver here and was on the bus: off now
0x1f000000 2097152 table of devices
4 areas with 2117632 bytes
old: whole
bus after raise old: 0
area: 8 of 8 pages as they were marked
one byte more: 0xffffc90000008000 is no address of the dead kernel
as another build: the dead kernel is build 12ab, and what is known is about 12a
as another start: what is known is from another start of this server
with the mark: memory of the dead Linux was given away already: by a test
used: pages: read as before
used: named: the memory at 0x1b0000000 was the dead Linux', and this one uses it already
used: crash: the memory at 0x1a8000000 was the dead Linux', and this one uses it already
used: added: the memory at 0x1a0000000 was the dead Linux', and this one uses it already
used: managed: the memory at 0x198000000 was the dead Linux', and this one uses it already
raise old then: NOTHING MAY BE GIVEN AWAY: the memory at 0x198000000 was the dead Linux', and this one uses it already
[   70.1] give: 134217728 bytes at 0x1b8000000: pages
[   70.2] give: 134217728 bytes at 0x1b0000000: named
[   70.3] give: 134217728 bytes at 0x1a8000000: crash
[   70.4] give: 134217728 bytes at 0x1a0000000: added
[   70.5] give: 134217728 bytes at 0x198000000: managed
leave for the disks of boot b1
"""


STEPS = ["start", "later", "reload", "reexec", "service-start", "service-restart", "service-stop"]
GROUPS = [("placed", "/system.slice/still-monitors.service"), ("loose", "/init.scope")]
MONITORS = "running\n" + "".join(
    f"{step} {name} beats {10 + 10 * number} file 0 socket 0 kvm 0 tun 0 kept 0 signals 0 group {group}\n"
    for number, step in enumerate(STEPS)
    for name, group in GROUPS
)
ENDS = "".join(
    f"look: monitor {name} ends by signal 15 after 90 beats, not opened: file 0 socket 0 kvm 0 tun 0 kept 0\n"
    for name, _ in GROUPS
)
GONE = ENDS.replace("file 0 socket 0 kvm 0 tun 0 kept 0", "file 80 socket 80 kvm 80 tun 80 kept 80")


# The same on a server that is only an ingress node.
CALLERS = {**WAKE, "keeps": "connections", "after_ms": None, "counter_khz": None, "found": None}
LOOK3 = (
    "look: the connections would go on now\n"
    + LINE.replace("memmap=1M$0x10 ", "").replace("raise.still=1@0x10 ", "")
    + "".join(LOOK.splitlines(keepends=True)[-2:])
)
LEFT = "1 of 4 processors did not answer the stop"


FIRST = "memory: 6000000 kB, processors 4\nlists: memory 7200000 kB, place 1048576 kB\ndoor: module loaded True, device not there\n"
FURTHER = """door: ok: owner, group and mode: 0 0 600
door: 0 wrong
too early: NOT PROTECTED: this Linux is the second one, awake since a crash, and none waits behind it: raise grow makes a place for one, or says why not
once more: it was done already since this Linux started:
127 MiB at 0x0 stay away: this Linux woke in a part of it
held: table of devices: pages 512, changed 3, written over 0, given 0
held: page tables: pages 9, changed 0, written over 0, given 0
held: kept region: pages 262144, changed 0, written over 0, given 0
held: kept keep: pages 262144, changed 40, written over 0, given 0
held: no memory of this server: pages 1, changed 0, written over 0, given 0
wrote: raise grow: table of devices: 3 pages, the entry of a card that this Linux has a driver for
wrote: raise grow: kept keep: 40 pages, the journal of the file system of /keep
came: 30 blocks of 128 MiB, pages 1250000, written over 1200000
memory: before 900000 kB, after 5900000 kB
nodes: 2, blocks of another node than before 0
lists: memory 7070000 kB, place 1048576 kB
processors 3, the next place: 40000000-7fffffff : Crash kernel
"""
BUSY = """since: table of devices: pages 512, changed 0
since: kept region: pages 262144, changed 0
since: kept keep: pages 262144, changed 2
wrote: since: kept keep: 1 pages, the first block of the file system of /keep
wrote: since: kept keep: 1 pages, a file in /keep
busy: 60 s, drive 9000 MiB, network 3000 MiB there and back, 0 pieces wrong
kernel: 0 lines about a refused access, a drive or a card
wrote: under load: table of devices: 3 pages, the entry of a card that this Linux has a driver for
wrote: under load: kept keep: 80 pages, the journal of the file system of /keep
wrote: under load: kept keep: 10 pages, the lists of the file system of /keep
held: table of devices: pages 512, changed 3, written over 0, given 0
held: page tables: pages 9, changed 0, written over 0, given 0
held: kept region: pages 262144, changed 0, written over 0, given 0
held: kept keep: pages 262144, changed 90, written over 0, given 0
"""
# Before raise arm the test makes another stand-in for a machine.
NONE_MADE = "since: kept region: pages 262144, changed 0\n"
MADE = """since: kept region: pages 262144, changed 68
wrote: since: kept region: 64 pages, the stand-in of this test
wrote: since: kept region: 4 pages, the module's lists about that stand-in
"""
USUAL = "busy: 60 s, drive 10000 MiB, network 3000 MiB there and back, 0 pieces wrong\n"
# With UEFI the third Linux writes into a page that raise grow keeps for it.
MARKED = "held: what the next Linux writes over: pages 1, changed 0, written over 0, given 0\nmarked: 1 pages for the next Linux to write over\n"
ZEROS = "written: 16 bytes of that page, from 0xf98 on, all zeros\n"
HOLE = "127 MiB at 0x40000000 stay away: a part of it was no memory of the dead Linux\n"
NOTHING = FURTHER.replace("came: 30 blocks of 128 MiB, pages 1250000, written over 1200000", "came: 0 blocks of 128 MiB, pages 0, written over 0").replace("after 5900000", "after 900000")
TAKEN_TOO = FURTHER.replace("page tables: pages 9, changed 0, written over 0, given 0", "page tables: pages 9, changed 9, written over 9, given 9")


def sizes(first, after, away, place=1024, named=None):
    """The two texts of a server with so many kB before the crash and so many after `raise grow`. In MiB: what did not come
    back in whole blocks, how large the next place is, and what `raise grow` gave a reason for."""
    pages = (after - 900000) // 4
    grew = FURTHER.replace("pages 1250000, written over 1200000", f"pages {pages}, written over {pages}")
    grew = grew.replace("after 5900000", f"after {after}").replace("127 MiB at 0x0", f"{away if named is None else named} MiB at 0x0")
    grew = grew.replace("memory 7070000 kB, place 1048576", f"memory {first + 1200000 - away * 1024} kB, place {place * 1024}")
    return grew, FIRST.replace("6000000", str(first)).replace("7200000", str(first + 1200000))


COUNTS = "[   30.1] NMI watchdog: Enabled. Permanently consumes one hw-PMU counter.\n"
NO_COUNTS = "[    0.4] NMI watchdog: Perf NMI watchdog permanently disabled\n"
WORKED = "look: 3 processors worked for 40 s\n"
RAN_OVER = "[   12.8] NMI received for unknown reason 20 on CPU 0.\n[   12.8] Kernel panic - not syncing: NMI: Not continuing\n"
SHORT = "no machine goes on: web-1: its state is torn; planted: " + 3945 * "x"
ENDED = " (/next ended: exit status: 1)"


def reason(wake, boot="b1", why=None):
    """What the first program leaves on the server's own drive when it starts the server again."""
    why = why or "; ".join(wake["reasons"]) or "/next did not mount the server's own system on /real"
    return json.dumps({"boot": boot, "utc": wake["utc"], "why": why}) + "\n"


def judged(kind, console, wake=WAKE, segfaults="", system="", old="", monitors="", last=None, modes="700 700 600\n", clock=(KHZ, ""), keeps="machines", further=FURTHER, first=FIRST, load=OWN_LOAD, processors=(1, 1), third=None, hole=False, busy=None, mounts=None, usual=USUAL, writers=1, uefi=False, zeros=None):
    """The word that count.py has for this round."""
    if last is None:
        last = "" if OWN in console or kind in ("stranger", "stuck") or not wake or not wake["processors"] else reason(wake)
    with tempfile.TemporaryDirectory() as folder:
        to = Path(folder) / f"{kind}-1"
        to.mkdir()
        (Path(folder) / "twice-1").mkdir(exist_ok=True)
        (Path(folder) / "twice-1/round.json").write_text(json.dumps({"khz": KHZ, "crash": processors[0]}))
        for name in "twice-1", f"{kind}-1":
            (Path(folder) / name / "first.txt").write_text(first)
        (Path(folder) / "twice-1/busy.txt").write_text(usual)
        (to / "further.txt").write_text(further)
        (to / "third.txt").write_text(further if third is None else third)
        loaded_by, at_load, at_crash, held = load
        for name, text in ("load.json", at_load), ("crash.load.json", at_crash), ("held.txt", held):
            (to / name).write_text(text)
        khz, measured = clock
        (to / "round.json").write_text(json.dumps({"kind": kind, "keeps": keeps, "deaf": 2 if "deaf" in kind or kind == "late" else -1, "crash": processors[1], "processors": 4, "boot": "b1", "khz": khz, "hole": hole, "loaded_by": loaded_by, "load": 0 if busy is None else 60, "writers": writers, "uefi": uefi} | ({"zeros": zeros[0]} if zeros else {})))
        (to / "zeros.txt").write_text("tables=0x7f9ec018 zeros=0x13ff07120\n")
        (to / "zeroed.txt").write_text(f"file: {zeros[1]}\n" if zeros else "")
        (to / "busy.txt").write_text(busy or "")
        (to / "measured.txt").write_text(measured)
        (to / "console.txt").write_text(console)
        (to / "wake.jsonl").write_text(json.dumps(wake) + "\n" if wake else "")
        if mounts is not None:
            (to / "mounts.txt").write_text(mounts)
        (to / "segfaults.txt").write_text(segfaults)
        (to / "system.txt").write_text(system)
        (to / "restart.txt").write_text(system)
        (to / "counters.txt").write_text(system)
        (to / "old.txt").write_text(old)
        (to / "monitors.txt").write_text(monitors)
        (to / "last.json").write_text(last)
        (to / "modes.txt").write_text(modes)
        run = subprocess.run(
            [sys.executable, "-I", HERE / "count.py", to], capture_output=True, text=True, check=False
        )
        return run.stdout.split(": ")[1] if run.returncode in (0, 1, 2) and run.stdout else run.stderr


def no(reason):
    """The record of a second Linux that did not go on."""
    return {**WAKE, "went_on": False, "reasons": [reason], "found": None}


def timed(kind, handed_on, measured, used=None):
    """A round in which only the rate of the time counter is of interest."""
    wake, look = (BOTH, LOOK2) if kind == "again" else (WAKE, LOOK)
    return kind, PANIC + look, {**wake, "counter_khz": used or KHZ}, "", "", "", "", None, "700 700 600\n", (handed_on, measured)


def loaded(*load, image="grow-1"):
    """The second of two crashes, into an image that was loaded in this way."""
    look = LOOK2.replace("my image is grow-1", f"my image is {image}")
    return "again", PANIC + look, BOTH, "", "", "", "", None, "700 700 600\n", (KHZ, ""), "machines", FURTHER, FIRST, load


def crashed(first, second, asleep):
    """The second of two crashes, on these processors."""
    return "again", PANIC + LOOK2, {**BOTH, "asleep": asleep}, "", "", "", "", None, "700 700 600\n", (KHZ, ""), "machines", FURTHER, FIRST, OWN_LOAD, (first, second)


def grown(further=FURTHER, first=FIRST, kind="again"):
    """A round in which only what `raise grow` did is of interest."""
    look, wake = (LOOK2, BOTH) if kind == "again" else (LOOK + OWN, WAKE)
    return kind, PANIC + look, wake, "", "", "", "", None, "700 700 600\n", (KHZ, ""), "machines", further, first


def third(text):
    """The second of two crashes, and this is what the third Linux did then."""
    return "again", PANIC + LOOK2, BOTH, "", "", "", "", None, "700 700 600\n", (KHZ, ""), "machines", FURTHER, FIRST, OWN_LOAD, (1, 1), text


def busy(old="", new="", usual=USUAL, by="grow"):
    """The second of two crashes, with a minute of full load before it."""
    text = BUSY.replace(old, new) if old else BUSY
    assert not old or text != BUSY, old
    load = OWN_LOAD if by == "grow" else ("arm", "{one}", "{another}", OWN_LOAD[3])
    look = LOOK2.replace("my image is grow-1", f"my image is {by}-1")
    return "again", PANIC + look, BOTH, "", "", "", "", None, "700 700 600\n", (KHZ, ""), "machines", FURTHER, FIRST, load, (1, 1), None, False, text, None, usual


def broken_piece(name, hole=True):
    """A server of which a piece of memory is broken, and what the line of the second Linux says of it."""
    look = LOOK.replace("memmap=1M$0x10 ", f"memmap=1M$0x10 {name}")
    return "whole", PANIC + look, WAKE, "", "", "", "", None, "700 700 600\n", (KHZ, ""), "machines", FURTHER, FIRST, OWN_LOAD, (1, 1), None, hole


MEMORY = (
    "[   14.8] planted by a test: broken memory at 0x12345000, on processor 1\n"
    "[   14.9] mce: [Hardware Error]: CPU 1: Machine Check Exception: 5 Bank 4: be00000000000135\n"
    "[   14.9] Kernel panic - not syncing: Fatal machine check on current CPU\n"
)
SMALL = "MemTotal:         894800 kB\n"
NONE_TAKEN = 2 * (SMALL + "NOT PROTECTED: the dead Linux died of a machine check, and which memory is broken is not known here\n") + SMALL


def uefi(second=FURTHER + MARKED, then=FURTHER + ZEROS + MARKED):
    """A round `again` on a server with UEFI."""
    return (*third(then)[:11], second, FIRST, OWN_LOAD, (1, 1), then, False, None, None, USUAL, 1, True)


LISTED = "[   14.8] planted: the firmware's list names 0x13ff07120 for the first image now, and not 0x7e562f98\n"
AS_IT_WAS = "4096 bytes, others 0, elsewhere 0, zeros from 0x120 on 0"
WRITTEN = "4096 bytes, others 16, elsewhere 0, zeros from 0x120 on 16"
# One of the 16 bytes of that page was 0 before.
IN_PAGE = "its page 7: 4096 bytes, others 15, elsewhere 0, zeros from 0x120 on 16"


def zeroed(kind, where, gone, listed=LISTED):
    """A round on a server with UEFI, and what became of the place that the firmware's list names: in a page of the stand-in for
    a machine, or in a file."""
    look = LOOK if kind.startswith("CONTROL") else LOOK.replace(" maxcpus=1", " maxcpus=1 initrdmem=0,1")
    if where == "machine" and gone != "none":
        look = look.replace("look: the region", f"look: {gone}\nlook: the region").replace("with 64 of", "with 63 of")
    file = "none" if where == "machine" else gone
    return (kind, listed + PANIC + look, WAKE, "", "", "", "", None, "700 700 600\n", (KHZ, ""), "machines", FURTHER, FIRST, OWN_LOAD,
            (1, 1), None, False, None, None, USUAL, 1, True, (where, file))


def zeroed_again(by, word=" initrdmem=0,1"):
    """The second of two crashes on such a server, into what `raise arm` or `raise grow` has loaded."""
    round = busy(by=by)
    look = LOOK2.replace("my image is grow-1", f"my image is {by}-1").replace(" maxcpus=1", f" maxcpus=1{word}")
    return ("again", LISTED + PANIC + look, *round[2:16], False, None, None, USUAL, 1, True, ("file", AS_IT_WAS))


def broken(console=MEMORY, further=NONE_TAKEN):
    """A crash of broken memory, and what `raise` said after it."""
    return "memory", console + LOOK + OWN, WAKE, "", "", "", "", None, "700 700 600\n", (KHZ, ""), "machines", further


def callers(kind, console, wake=CALLERS):
    """A round on a server without machines."""
    return kind, PANIC + console, wake, "", "", "", "", None, "700 700 600\n", (KHZ, ""), "connections"


def alive(wake, said):
    """The record of a second Linux that saw a processor of the dead one that had not stopped."""
    return {**wake, "went_on": False, "reasons": [said], "found": None, "processors": None, "after_ms": None}


ALIVE = "processor 2 (APIC 2) did not answer the stop"
ALONE = f"raise-first: NOT GOING ON: {ALIVE}\nraise-first: NOT GOING ON: the kept disk is left alone, so the reasons are on the console only\n"
ROOM = "raise-first: 32 MiB of the kept disk are free for what is written now\n"
BESIDE = LOOK.replace(" 0 of 917210", " 12 of 917210").replace("counted 0", "counted 99")
WROTE = LOOK3.replace(" 0 of 917210", " 12 of 917210").replace("counted 0", "counted 99")

def opened(kind, console, mounts, wake=None, modes="700 700\n"):
    """A round that has also counted how often the kept disk was mounted: before the crash, and after the second Linux."""
    return kind, PANIC + console, wake, "", "", "", "", None, modes, (KHZ, ""), "machines", FURTHER, FIRST, OWN_LOAD, (1, 1), None, False, None, mounts


TOLD = {
    "protected": False,
    "why": ["this Linux is the second one, awake since a crash, and none waits behind it: raise grow makes a place for one, or says why not"],
    "comeback": True,
    "crashes": 1,
    "last_crash": {"utc": 5, "text": "it went on in a second Linux"},
    "notes": ["there is no watchdog here: when a restart of this server hangs, somebody has to press reset"],
}


def said(without=TOLD, then=None):
    """What raise status said there, without a watchdog and then with one."""
    return json.dumps(without) + "\n" + json.dumps(then or {**without, "notes": []}) + "\n"


def restart(kind, end="back after 131 s\n", console=OWN + "[    9.0] hang: planted: this driver's shutdown never returns\n", before=WATCHED, status=said()):
    """A round in which a driver hangs while the second Linux restarts the server."""
    return kind, PANIC + LOOK + console, WAKE, "", status + before + end


CASES = [
    ("a round that is right", "as it has to be", ("whole", PANIC + LOOK)),
    ("a crash without a word of a panic", "as it has to be", ("oops", OOPS + LOOK)),
    ("the same in a program's call", "as it has to be", ("program", OOPS + LOOK)),
    ("a page of memory that breaks", "as it has to be", broken()),
    ("another crash than that", "WRONG", broken(PANIC)),
    ("raise grow takes memory after it", "WRONG", broken(further=NONE_TAKEN[: -len(SMALL)] + SMALL.replace("894800", "2598668"))),
    ("raise loaded forgets it", "WRONG", broken(further=NONE_TAKEN.replace("NOT PROTECTED", "protected", 1))),
    ("nothing is said of it", "WRONG", broken(further="")),
    ("a panic where that was planted", "WRONG", ("program", PANIC + LOOK)),
    ("an oops where a panic was planted", "WRONG", ("whole", PANIC + OOPS[OOPS.index("[   14.9] BUG") :] + LOOK)),
    ("a second panic", "WRONG", ("whole", PANIC + LOOK + "[    2.0] Kernel panic - not syncing: Fatal exception\n")),
    ("a processor that hangs", "WRONG", ("whole", PANIC + LOOK + "[   30.0] watchdog: BUG: soft lockup - CPU#1\n")),
    ("no crash of ours", "INCOMPLETE", ("whole", LOOK)),
    ("marked pages of the dead Linux are gone", "WRONG", ("whole", PANIC + LOOK.replace("Linux 1000", "Linux 999"))),
    ("marked pages of the kept region are gone", "WRONG", ("whole", PANIC + LOOK.replace("kept 1000", "kept 0"))),
    ("own marked pages are gone", "WRONG", ("whole", PANIC + LOOK.replace("whole 1000;", "whole 999;"))),
    ("somebody wrote", "WRONG", ("whole", PANIC + LOOK.replace(" 0 of 917210", " 1 of 917210"))),
    ("it did not go on", "WRONG", ("whole", PANIC, {**WAKE, "went_on": False, "reasons": ["a"]})),
    ("the server's own system stays", "as it has to be", ("system", PANIC + LOOK + OWN, WAKE, "", SECOND + STAYED)),
    ("it never started", "INCOMPLETE", ("system", PANIC + LOOK, WAKE, "", SECOND + STAYED)),
    ("it is gone after a while", "WRONG", ("system", PANIC + LOOK + OWN, WAKE, "", SECOND + AWAY)),
    ("it was gone before the first login", "WRONG", ("system", PANIC + LOOK + OWN, WAKE, "", USUAL + STAYED)),
    ("it stays, but the dump tool is on", "WRONG", ("system", PANIC + LOOK + OWN, WAKE, "", SECOND.replace("masked", "enabled") + STAYED)),
    ("the dump tool takes it away", "as it has to be", ("CONTROL-system", PANIC + LOOK + OWN + DUMP, WAKE, "", USUAL + STAYED)),
    ("it goes away without the dump tool", "WRONG", ("CONTROL-system", PANIC + LOOK + OWN, WAKE, "", USUAL + STAYED)),
    ("the dump tool ran and it stays all the same", "WRONG", ("CONTROL-system", PANIC + LOOK + OWN + DUMP, WAKE, "", SECOND + STAYED)),
    ("a restart that hangs is ended", "as it has to be", restart("restart")),
    ("nobody ends it", "WRONG", restart("restart", "hangs, 300 s after the word\n")),
    ("it did not hang", "INCOMPLETE", restart("restart", "back after 12 s\n", OWN)),
    ("it came back too early for a watchdog", "WRONG", restart("restart", "back after 20 s\n")),
    ("no watchdog was there", "WRONG", restart("restart", before=WATCHED.replace("i6300ESB timer\n", ""))),
    ("nobody set two minutes", "WRONG", restart("restart", before=WATCHED.replace("2min", "10min"))),
    ("raise status says that it is protected", "WRONG", restart("restart", status=said({**TOLD, "protected": True}))),
    ("raise status knows of no crash", "WRONG", restart("restart", status=said({**TOLD, "last_crash": None}))),
    ("raise status misses a watchdog that is there", "WRONG", restart("restart", status=said(then=TOLD))),
    ("raise status says nothing", "WRONG", restart("restart", status="")),
    ("the kernel stops the watchdog", "as it has to be", restart("CONTROL-restart", "hangs, 300 s after the word\n")),
    ("the kernel stops it, and it ends all the same", "WRONG", restart("CONTROL-restart")),
    ("disks of another boot", "as it has to be", ("disks", PANIC, no(OTHER_BOOT))),
    ("the module loaded all the same", "WRONG", ("disks", PANIC, {**no(OTHER_BOOT), "found": FOUND})),
    ("no copy of the crash path's room", "WRONG", ("whole", PANIC + LOOK.replace("look: the copy", "look: a copy"))),
    ("a copy that is of another crash", "WRONG", ("whole", PANIC + LOOK.replace("crash: 1", "crash: 0"))),
    ("a region with a page that is not as it was", "WRONG", ("whole", PANIC + LOOK.replace("64 of", "63 of"))),
    ("two crashes, the first of them", "as it has to be", ("twice", PANIC + LOOK + OWN)),
    ("two crashes, and no own system between", "WRONG", ("twice", PANIC + LOOK)),
    ("two crashes, the second of them", "as it has to be", ("again", PANIC + LOOK2, BOTH)),
    ("the second one without what was kept over the first", "WRONG", ("again", PANIC + LOOK, WAKE)),
    ("the second one with what was kept before, but not as it was", "WRONG", ("again", PANIC + LOOK2.replace("1 of 1", "0 of 1"), BOTH)),
    ("a crash into the image that raise arm put there after raise grow", "as it has to be", loaded("arm", "{one}", "{another}", OWN_LOAD[3], image="arm-1")),
    ("another image than the one that raise grow loaded", "WRONG", loaded("grow", "{one}", "{another}", OWN_LOAD[3])),
    ("one that the kernel does not hold as it was loaded", "WRONG", loaded("grow", "{one}", "{one}", "NOT PROTECTED: it changed\nends with 1\n")),
    ("a Linux that woke from another image", "WRONG", loaded(*OWN_LOAD, image="arm-1")),
    ("one that does not say from which image it is", "WRONG", ("again", PANIC + LOOK2.replace("look: my image", "look: an image"), BOTH)),
    ("a raise arm that changed nothing", "WRONG", loaded("arm", "{one}", "{one}", OWN_LOAD[3], image="arm-1")),
    ("nothing written down of the load", "WRONG", loaded("grow", "", "", OWN_LOAD[3])),
    # The processor that the server started with sleeps from the first crash on that is not on it.
    ("both crashes on processor 0, and none sleeps", "as it has to be", crashed(0, 0, None)),
    ("both on processor 0, and one sleeps", "WRONG", crashed(0, 0, 0)),
    ("the first on processor 0, and the second not", "as it has to be", crashed(0, 1, 0)),
    ("the same, and no word of the one that sleeps", "WRONG", crashed(0, 1, None)),
    # Its processor 0 is the one that had the crash before.
    ("the second on processor 0, and the first not", "as it has to be", crashed(1, 0, 0)),
    ("the same, and none sleeps", "WRONG", crashed(1, 0, None)),
    # What the second Linux left out has no name in the third one any more.
    ("a minute of full load after raise grow", "as it has to be", busy()),
    ("a load that ended early", "WRONG", busy("busy: 60 s", "busy: 20 s")),
    ("no word of the load", "WRONG", busy("busy: ", "")),
    ("a card that is slow, and was so before the first crash", "as it has to be",
     busy("network 3000", "network 200", "busy: 60 s, drive 10000 MiB, network 208 MiB there and back, 0 pieces wrong\n")),
    ("a card that got much slower", "WRONG",
     busy("network 3000", "network 200", "busy: 60 s, drive 10000 MiB, network 440 MiB there and back, 0 pieces wrong\n")),
    ("a card that was nearly none before either", "WRONG",
     busy("network 3000", "network 50", "busy: 60 s, drive 10000 MiB, network 36 MiB there and back, 0 pieces wrong\n")),
    ("nobody measured the load before the first crash", "WRONG", busy(usual="")),
    ("a shorter load before the first crash", "WRONG", busy(usual=USUAL.replace("60 s, drive 10000 MiB, network 3000", "15 s, drive 2500 MiB, network 750"))),
    ("a drive that stood still", "WRONG", busy("drive 9000", "drive 200")),
    ("a card that stood still", "WRONG", busy("network 3000", "network 200")),
    ("bytes that came back as others", "WRONG", busy(" 0 pieces", " 1 pieces")),
    ("an access that the IOMMU refused", "WRONG", busy("kernel: 0", "kernel: 2")),
    ("a page table that changed under load", "WRONG", busy("pages 9, changed 0", "pages 9, changed 1")),
    ("a kept page that was given out under load", "WRONG", busy("pages 262144, changed 0, written over 0, given 0", "pages 262144, changed 0, written over 0, given 1")),
    ("nothing said of the kept region", "WRONG", busy("held: kept region", "held: another")),
    ("a stand-in that the test made before raise arm", "as it has to be", busy(NONE_MADE, MADE, by="arm")),
    ("the same pages, and the test made none", "WRONG", busy(NONE_MADE, MADE)),
    ("a stand-in that was made, and no page of it was seen", "WRONG", busy(by="arm")),
    ("half of a stand-in", "WRONG", busy(NONE_MADE, MADE.replace("64 pages", "32 pages").replace("changed 68", "changed 36"), by="arm")),
    ("one more page of the kept region before the load", "WRONG",
     busy(NONE_MADE, MADE.replace("changed 68", "changed 69") + "wrote: since: kept region: 1 pages, UNKNOWN, in its pages\n", by="arm")),
    ("one more that nobody was asked about", "WRONG", busy(NONE_MADE, MADE.replace("changed 68", "changed 69"), by="arm")),
    ("nobody looked at the kept region before the load", "WRONG", busy(NONE_MADE, "")),
    ("a page table that changed before the load", "WRONG",
     busy(NONE_MADE, NONE_MADE + "since: page tables: pages 9, changed 1\nwrote: since: page tables: 1 pages, UNKNOWN\n")),
    ("the entry of a card without a driver", "WRONG",
     busy("devices: 3 pages, the entry of a card that this Linux has a driver for", "devices: 3 pages, UNKNOWN, the entry of 0000:00:06.0")),
    ("changes in /keep whose writer nobody names", "WRONG", busy("wrote: under load: kept keep: 10 pages, the lists of the file system of /keep\n", "")),
    ("a round from before the writers were asked for", "as it has to be",
     (*busy(BUSY, "".join(line for line in BUSY.splitlines(True) if not line.startswith(("since: ", "wrote: ")))), 0)),
    ("a table that raise grow leaves changed, and nobody says by whom", "WRONG",
     third(FURTHER.replace("wrote: raise grow: table of devices: 3 pages, the entry of a card that this Linux has a driver for\n", ""))),
    ("the third Linux takes what was never memory", "WRONG", third(FURTHER.replace("server: pages 1, changed 0, written over 0, given 0", "server: pages 256, changed 0, written over 256, given 256"))),
    ("it takes nothing", "WRONG", third(NOTHING)),
    ("nobody wrote into the file that the firmware's list names", "as it has to be", zeroed("whole", "file", AS_IT_WAS)),
    ("somebody did", "WRONG", zeroed("whole", "file", WRITTEN)),
    ("nobody wrote into the page of a machine", "as it has to be", zeroed("whole", "machine", "none")),
    ("somebody wrote zeros there", "WRONG", zeroed("whole", "machine", IN_PAGE)),
    ("the firmware's list names another place", "WRONG", zeroed("whole", "machine", "none", LISTED.replace("07120", "08120"))),
    ("nobody changed that list", "WRONG", zeroed("whole", "file", AS_IT_WAS, "")),
    ("the line does not keep the second Linux from there", "WRONG",
     (*zeroed("whole", "file", AS_IT_WAS)[:1], LISTED + PANIC + LOOK, *zeroed("whole", "file", AS_IT_WAS)[2:])),
    ("nobody wrote there after a second crash into what raise grow has loaded", "as it has to be", zeroed_again("grow")),
    ("and after one into what raise arm has loaded", "as it has to be", zeroed_again("arm")),
    ("the line of raise grow has not that word", "WRONG", zeroed_again("grow", "")),
    ("the line of raise arm has not that word", "WRONG", zeroed_again("arm", "")),
    ("the line of raise grow has it twice", "WRONG", zeroed_again("grow", " initrdmem=0,1 initrdmem=0,1")),
    ("the control writes zeros into the file", "as it has to be",
     zeroed("CONTROL-zeros", "file", WRITTEN)),
    ("the control writes zeros into a page of a machine", "as it has to be", zeroed("CONTROL-zeros", "machine", IN_PAGE)),
    ("the control writes nothing into a file", "WRONG", zeroed("CONTROL-zeros", "file", AS_IT_WAS)),
    ("the control writes nothing into a machine", "WRONG", zeroed("CONTROL-zeros", "machine", "none")),
    ("the control writes more than that", "WRONG", zeroed("CONTROL-zeros", "machine", IN_PAGE.replace("elsewhere 0", "elsewhere 1"))),
    ("what it writes are no zeros", "WRONG", zeroed("CONTROL-zeros", "machine", IN_PAGE.replace("on 16", "on 15"))),
    ("it writes zeros at another place of the file", "WRONG", zeroed("CONTROL-zeros", "file", WRITTEN.replace("elsewhere 0", "elsewhere 16").replace("on 16", "on 0"))),
    ("in that control the file is empty afterwards", "WRONG", zeroed("CONTROL-zeros", "file", "0 bytes, others 0, elsewhere 0, zeros from 0x120 on 0")),
    ("the file is empty after a round", "WRONG", zeroed("whole", "file", "0 bytes, others 0, elsewhere 0, zeros from 0x120 on 0")),
    ("the file ends before that place", "WRONG", zeroed("whole", "file", "256 bytes, others 0, elsewhere 0, zeros from 0x120 on 0")),
    ("the control on a server without UEFI shows nothing", "WRONG", ("CONTROL-zeros", PANIC + LOOK)),
    ("a third Linux on a server with UEFI, before a word kept it from writing", "as it has to be", uefi()),
    ("raise grow does not know the page that it writes over", "WRONG", uefi(second=FURTHER)),
    ("that page was given to somebody", "WRONG", uefi(second=FURTHER + MARKED.replace("written over 0, given 0", "written over 1, given 1"))),
    ("it wrote nothing there", "WRONG", uefi(then=FURTHER + "written: 0 bytes of that page\n" + MARKED)),
    ("that page has other bytes too", "WRONG", uefi(then=FURTHER + ZEROS.replace("16 bytes", "17 bytes").replace("all", "not all") + MARKED)),
    ("a hole that the second Linux had named already", "as it has to be", third(FURTHER + HOLE.replace("away:", "away since an earlier crash:"))),
    ("it finds a hole where the second Linux had all", "WRONG", third(FURTHER + HOLE)),
    ("it takes what devices use", "WRONG", third(TAKEN_TOO)),
    ("nobody looked at what it did", "WRONG", third("")),
    ("a line with a place of the start before", "WRONG", ("again", PANIC + LOOK2.replace("is elf", "is elfcorehdr=0x5 elf"), BOTH)),
    ("others can read what is kept", "WRONG", ("whole", PANIC + LOOK, WAKE, "", "", "", "", None, "755 755 644\n")),
    ("another rate of the time counter", "WRONG", ("whole", PANIC + LOOK, {**WAKE, "counter_khz": KHZ + 1})),
    ("no rate was handed on", "WRONG", timed("whole", None, "")),
    ("the third Linux got another one than the second", "WRONG", timed("again", KHZ + 9, "", KHZ + 9)),
    ("the second Linux measures it itself", "as it has to be", timed("CONTROL-clock", None, f"{KHZ}\n", KHZ + 9)),
    ("and finds the same", "WRONG", timed("CONTROL-clock", None, f"{KHZ}\n")),
    ("a processor that stays asleep and is not named", "WRONG", ("whole", PANIC + LOOK, {**WAKE, "asleep": None})),
    ("another one is named", "WRONG", ("whole", PANIC + LOOK, {**WAKE, "asleep": 1})),
    ("a line with a word twice", "WRONG", ("whole", PANIC + LOOK.replace("panic=-1", "x=1 x=1 panic=-1"))),
    ("a line without a place of the dead one's memory", "WRONG", ("whole", PANIC + LOOK.replace("elfcorehdr=0x1f000000 ", ""))),
    ("a line for another crash", "WRONG", ("whole", PANIC + LOOK.replace("raise.boot=b1", "raise.boot=b2"))),
    ("no line at all", "WRONG", ("whole", PANIC + LOOK.replace(LINE, ""))),
    ("a module that found no region", "WRONG", ("whole", PANIC + LOOK, {**WAKE, "found": {**FOUND, "regions": 0}})),
    ("a module that did not find all", "WRONG", ("whole", PANIC + LOOK, {**WAKE, "found": None})),
    ("another layout of the kept memory", "as it has to be", ("layout", PANIC + TAKEN, no(LAYOUT))),
    ("where the copy stays", "WRONG", ("layout", PANIC, no(LAYOUT))),
    ("kept memory with nothing in it", "as it has to be", ("unused", PANIC + TAKEN, no(UNUSED))),
    ("that goes on all the same", "WRONG", ("unused", PANIC + LOOK)),
    ("no device for network cards", "as it has to be", ("device", PANIC, no(DEVICE))),
    ("another reason than that", "WRONG", ("device", PANIC, no(UNUSED))),
    ("the own system is not told", "WRONG", ("disks", PANIC, no(OTHER_BOOT), "", "", "", "", "")),
    ("it is told of another crash", "WRONG", ("disks", PANIC, no(OTHER_BOOT), "", "", "", "", reason(no(OTHER_BOOT), "b0"))),
    ("it is told another time", "WRONG", ("disks", PANIC, no(OTHER_BOOT), "", "", "", "", reason({**no(OTHER_BOOT), "utc": 1}))),
    ("it is told another reason", "WRONG", ("disks", PANIC, no(OTHER_BOOT), "", "", "", "", reason(no(UNUSED)))),
    ("the program's own words", "as it has to be", ("words", PANIC + LOOK, WAKE, "", "", "", "", reason(WAKE, why=SHORT + ENDED))),
    ("all of them", "WRONG", ("words", PANIC + LOOK, WAKE, "", "", "", "", reason(WAKE, why=SHORT + "x" + ENDED))),
    ("old counters are quiet", "as it has to be", ("counters", PANIC + LOOK + WORKED, WAKE, "", COUNTS)),
    ("an old counter ran over", "WRONG", ("counters", PANIC + LOOK + RAN_OVER, WAKE, "", COUNTS)),
    ("not every processor worked", "WRONG", ("counters", PANIC + LOOK + WORKED.replace("3 proc", "2 proc"), WAKE, "", COUNTS)),
    ("nothing counted before the crash", "INCOMPLETE", ("counters", PANIC + LOOK + WORKED, WAKE, "", "")),
    ("a processor without counters", "INCOMPLETE", ("counters", PANIC + LOOK + WORKED, WAKE, "", NO_COUNTS)),
    ("not how it ended", "WRONG", ("words", PANIC + LOOK, WAKE, "", "", "", "", reason(WAKE, why=SHORT))),
    ("only how it ended", "WRONG", ("words", PANIC + LOOK, WAKE, "", "", "", "", reason(WAKE, why="/next ended: exit status: 1"))),
    ("a strange card", "as it has to be", ("stranger", PANIC, no(STRANGER))),
    ("a strange card, and an older reason on the drive", "as it has to be", ("stranger", PANIC, no(STRANGER), "", "", "", "", reason(no(UNUSED), "b0"))),
    ("a strange card, and its drive is written", "WRONG", ("stranger", PANIC, no(STRANGER), "", "", "", "", reason(no(STRANGER)))),
    ("a card that stays on the bus", "as it has to be", ("stuck", PANIC + STUCK, no(STAYS))),
    ("another card is named", "WRONG", ("stuck", PANIC + STUCK.replace("05.0", "04.0"), no(STAYS))),
    ("no card stays there", "WRONG", ("stuck", PANIC, no(STAYS))),
    ("a card stays there and it goes on", "WRONG", ("stuck", PANIC + STUCK + LOOK)),
    ("one device that does not work", "WRONG", ("whole", PANIC + LOOK.replace(f"{DEVICES} devices", f"{DEVICES - 1} devices"))),
    ("disks of another boot, and it goes on", "WRONG", ("disks", PANIC + LOOK)),
    ("a deaf processor", "as it has to be", ("deaf", PANIC, alive(WAKE, ALIVE))),
    ("another one is named as deaf", "WRONG", ("deaf", PANIC, alive(WAKE, ALIVE.replace("2", "1")))),
    ("a deaf processor, and the kept disk is left alone", "as it has to be", opened("deaf", ALONE, "2\n2\n")),
    ("and so is the list of an older crash", "as it has to be", opened("deaf", ALONE, "2\n2\n", modes="700 700 600\n")),
    ("where somebody has mounted it all the same", "WRONG", opened("deaf", ALONE, "2\n3\n")),
    ("where room was made on it", "WRONG", opened("deaf", ROOM + ALONE, "2\n2\n")),
    ("where the reason was written there", "WRONG", opened("deaf", ALONE, "2\n2\n", alive(WAKE, ALIVE), "700 700 600\n")),
    ("where it was opened as before", "WRONG", opened("deaf", ROOM + ALONE.splitlines()[0], "2\n3\n", alive(WAKE, ALIVE), "700 700 600\n")),
    ("where another processor is named", "WRONG", opened("deaf", ALONE.replace("processor 2", "processor 1"), "2\n2\n")),
    ("where no reason is named", "WRONG", opened("deaf", ALONE.splitlines()[1], "2\n2\n")),
    ("where nothing says that it is left alone", "INCOMPLETE", opened("deaf", ALONE.splitlines()[0], "2\n2\n")),
    ("where nobody counted", "INCOMPLETE", opened("deaf", ALONE, "2\n")),
    ("where others can read it", "WRONG", opened("deaf", ALONE, "2\n2\n", modes="755 700\n")),
    ("one that hears it late", "as it has to be", opened("late", ALONE, "2\n2\n")),
    ("a round that is right opens it once", "as it has to be", opened("whole", LOOK, "2\n3\n", WAKE, "700 700 600\n")),
    ("a count that does not see that", "WRONG", opened("whole", LOOK, "2\n2\n", WAKE, "700 700 600\n")),
    ("the check taken out, and it opens the disk", "as it has to be", opened("CONTROL-deaf", BESIDE, "2\n3\n", {**alive(WAKE, ALIVE), "went_on": True}, "700 700 600\n")),
    ("the check taken out, and it does not", "WRONG", opened("CONTROL-deaf", BESIDE, "2\n2\n", {**alive(WAKE, ALIVE), "went_on": True}, "700 700 600\n")),
    ("a server without machines", "as it has to be", callers("whole", LOOK3)),
    ("where the machines go on", "WRONG", callers("whole", LOOK)),
    ("one that is judged as one with machines", "WRONG", callers("whole", LOOK3, {**CALLERS, "keeps": "machines"})),
    ("one with a region on its line", "WRONG", callers("whole", LOOK3.replace("memmap=1M!", "memmap=1M$0x10 memmap=1M!"))),
    ("one with a place for answers on its line", "WRONG", callers("whole", LOOK3.replace("raise.boot", "raise.still=1@0x10 raise.boot"))),
    ("one where the module found something", "WRONG", callers("whole", LOOK3, {**CALLERS, "found": FOUND})),
    ("one where somebody wrote", "WRONG", callers("whole", WROTE)),
    ("one with a deaf processor", "as it has to be", callers("deaf", "", alive(CALLERS, LEFT))),
    ("that goes on all the same", "WRONG", callers("deaf", LOOK3)),
    ("that says another number", "WRONG", callers("deaf", "", alive(CALLERS, LEFT.replace("1 of", "2 of")))),
    ("the control that does not care", "as it has to be", callers("CONTROL-deaf", WROTE, {**alive(CALLERS, LEFT), "went_on": True})),
    ("and where nobody wrote", "WRONG", callers("CONTROL-deaf", LOOK3, {**alive(CALLERS, LEFT), "went_on": True})),
    ("a fault of the computer below", "INCOMPLETE", ("whole", PANIC + LOOK, WAKE, "a[1]: segfault at 1 ip 2 sp 3 error 46\n")),
]


# Each of these takes away one thing that has to be there.
CASES += [("what is still in use", "as it has to be", ("old", PANIC + LOOK, WAKE, "", "", OLD))] + [
    (f"without: {line}", "WRONG", ("old", PANIC + LOOK, WAKE, "", "", OLD.replace(line, other)))
    for line, other in [
        ("0x1f000000 2097152 table", "0x1f001000 2097152 table"),
        ("ring of commands", "ring"),
        ("log of events", "log"),
        ("page tables of 0000:00:04.0", "page tables of 0000:00:05.0"),
        ("driver none", "driver e1000e"),
        ("program: 0", "program: 1"),
        ("back: 1", "back: 0"),
        ("raise old: 0", "raise old: 1"),
        ("card 0000:00:04.0 (8086", "card 0000:00:05.0 (8086"),
        ("area: 8 of 8", "area: 7 of 8"),
        ("one byte more: 0xffffc90000008000 is no address of the dead kernel", "one byte more: read as before"),
        ("as another build: the", "as another build: read as before, the"),
        ("as another start: what", "as another start: read as before, what"),
        ("with the mark: memory", "with the mark: read as before, memory"),
        ("used: pages: read as before", "used: pages: "),
        ("bytes at 0x1b8000000: pages", "bytes at 0x1b8000000: nothing"),
        ("used: named: the memory at 0x1b0000000", "used: named: the memory at 0x1b8000000"),
        ("used: crash: the memory at 0x1a8000000", "used: crash: read as before, 0x1a8000000"),
        ("used: added: the memory at 0x1a0000000", "used: added: read as before, 0x1a0000000"),
        ("used: managed: the memory at 0x198000000", "used: managed: read as before, 0x198000000"),
        ("raise old then: NOTHING MAY BE GIVEN AWAY", "raise old then: 16 areas"),
        ("disks of boot b1", "disks of boot b2"),
        ("old: whole", "NOTHING MAY BE GIVEN AWAY"),
    ]
]


def beside(kind="monitors", text=MONITORS, ends=ENDS):
    return kind, PANIC + LOOK + OWN + ends, WAKE, "", "", "", text


CASES += [("two monitors", "as it has to be", beside())] + [
    (f"with: {other!r}", "WRONG", beside(text=MONITORS.replace(line, other)))
    for line, other in [
        ("reexec placed beats 40", "reexec placed beats 30"),
        ("30 file 0 socket 0 kvm 0 tun 0 kept 0 signals 0", "30 file 0 socket 0 kvm 0 tun 0 kept 0 signals 1"),
        ("signals 0 group /system.slice/still-monitors.service\nlater", "signals 0 group /init.scope\nlater"),
        ("service-stop placed beats 70", "service-stop placed is gone"),
    ]
] + [
    ("a broken piece of memory that the second Linux is told of", "as it has to be", broken_piece("memmap=1M%0x30-1+5 ")),
    ("one that it is not told of", "WRONG", broken_piece("")),
    ("one that is not there", "WRONG", broken_piece("memmap=1M%0x30-1+5 ", hole=False)),
    ("memory that came back", "as it has to be", grown()),
    ("memory that came back only in part", "WRONG", grown(*sizes(6000000, 5000000, 900))),
    ("a page table that was given out", "WRONG", grown(TAKEN_TOO)),
    ("the same where it has to be so", "as it has to be", grown(TAKEN_TOO, kind="CONTROL-grow")),
    ("nothing given out where it has to be so", "WRONG", grown(kind="CONTROL-grow")),
    ("a change in the kept region", "WRONG", grown(FURTHER.replace("262144, changed 0", "262144, changed 1"))),
    ("a page that is somebody else's", "WRONG", grown(FURTHER.replace("pages 1, changed 0, written over 0, given 0", "pages 1, changed 0, written over 0, given 1"))),
    ("new memory that was not written over", "WRONG", grown(FURTHER.replace("over 1200000", "over 400"))),
    # The lists of the kernel show where the memory is that did not come back.
    ("a small server, of which three blocks are a large part", "as it has to be", grown(*sizes(3005216, 2632204, 174, 1280))),
    ("683 MiB less, and no list shows where they are", "WRONG", grown(*sizes(6000000, 5300000, 127))),
    ("the same with a place that shows it", "as it has to be", grown(*sizes(6000000, 5300000, 127, 1600))),
    ("blocks that stay away without a reason", "WRONG", grown(*sizes(6000000, 5600000, 384, named=127))),
    ("blocks of which a part was left by an earlier Linux", "as it has to be", grown(*(text.replace("127 MiB at 0x0", "127 MiB at 0x0 stay away since an earlier crash: this Linux woke in a part of it\n257 MiB at 0x8") for text in sizes(6000000, 5600000, 384, named=127)))),
    ("more than what may stay away on any server", "WRONG", grown(*sizes(33554432, 32374784, 1152))),
    ("no list of the memory", "WRONG", grown(first=FIRST.replace("lists: ", "list: "))),
    ("a server that got nothing", "WRONG", grown(NOTHING, first=FIRST.replace("6000000", "900000"))),
    ("new pages, and no new memory", "WRONG", grown(FURTHER.replace("before 900000", "before 5900000"))),
    ("two processors less", "WRONG", grown(FURTHER.replace("processors 3", "processors 2"))),
    ("memory of the second node that went to the first", "WRONG", grown(FURTHER.replace("than before 0", "than before 9"))),
    ("nobody looked at the nodes", "WRONG", grown(FURTHER.replace("nodes: 2,", "node: 2,"))),
    ("it broke off", "WRONG", grown(FURTHER.partition("came:")[0])),
    ("a door that lets somebody in", "WRONG", grown(FURTHER.replace("door: 0 wrong", "door: 1 wrong"))),
    ("raise arm before it names another reason", "WRONG", grown(FURTHER.replace("this Linux is the second one", "this start found no single free piece"))),
    ("nobody asked raise arm before it", "WRONG", grown(FURTHER.replace("too early: ", "later: "))),
    ("a second call that does it once more", "WRONG", grown(FURTHER.replace("once more: it was done already", "once more: this Linux has"))),
    ("a door in the first Linux", "WRONG", grown(first=FIRST.replace("not there", "THERE"))),
    ("monitors beside nothing", "INCOMPLETE", ("monitors", PANIC + LOOK + ENDS, WAKE, "", "", "", MONITORS)),
    ("monitors that do not end", "WRONG", beside(ends="")),
    ("a monitor without the tunnel once", "WRONG", beside(ends=ENDS.replace("tun 0", "tun 1", 1))),
    ("the old change of root", "as it has to be", beside("CONTROL-monitors", ends=GONE)),
    ("the old change of root that takes nothing away", "WRONG", beside("CONTROL-monitors")),
    ("one that takes only one name away", "WRONG", beside("CONTROL-monitors", ends=GONE.replace("kvm 80", "kvm 0"))),
    ("one where a name was never there", "WRONG", beside("CONTROL-monitors", ends=GONE.replace("tun 80", "tun 90"))),
]

ONCE = (
    "           raise-901     [002] .....    40.999990: list_begin: (crash_handle_hotplug_event+0x4/0x260)\n"
    "           raise-901     [002] .....    41.000420: list_end: (crash_memhp_notifier+0x5b/0x80 <- crash_handle_hotplug_event)\n"
)
LISTS = [
    ("two lists", [430, 430], "# tracer: nop\n" + ONCE + ONCE),
    ("one that did not end", None, ONCE + ONCE.splitlines()[0]),
    ("one of which the begin was lost", None, ONCE.splitlines()[1]),
    ("no list at all", None, "# tracer: nop\n"),
]


def spans(text):
    try:
        return lists.spans(text)
    except ValueError:
        return None


def main():
    failed = 0
    for what, want, case in LISTS:
        got = spans(case)
        failed += got != want
        print(f"{'ok  ' if got == want else 'FAIL'}  {what}: {got}")
    for what, want, case in CASES:
        got = judged(*case)
        failed += got != want
        print(f"{'ok  ' if got == want else 'FAIL'}  {what}: {got}")
    print(f"count: {len(CASES) + len(STEPS) + len(LISTS) - failed} ok, {failed} failed")
    sys.exit(failed > 0)


def test_count_sees_what_is_wrong():
    for what, want, case in CASES:
        assert judged(*case) == want, what
    for what, want, case in LISTS:
        assert spans(case) == want, what


if __name__ == "__main__":
    main()
