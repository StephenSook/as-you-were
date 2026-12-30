#!/usr/bin/env python3
"""Counts what the raw output of rounds of still.sh shows. Usage: count.py <folder of a round>..."""

import json
import re
import sys
from collections import Counter
from pathlib import Path

LOOK = re.compile(
    r"look: (\d+) of (\d+) pages changed, first (\S+); own marked pages whole (\d+); a deaf processor counted (\d+)"
)
# A fault of the virtual computer itself, which kills all programs on one processor.
FOREIGN = re.compile(r"segfault at .* error 4[46]\b|exitcode=0x0000008b")
FAULT = re.compile(r"Oops: .*\[#\d+\]")
STAYED = re.compile(r"look: still here after (\d+) s")
WORKED = re.compile(r"look: (\d+) processors worked for (\d+) s")
# Linux says so when its own watch over processors that hang runs, on a counter of each of them.
COUNTS = "NMI watchdog: Enabled. Permanently consumes one hw-PMU counter."
# What look.c writes down, as far as it is handed on, and how it ended behind it.
SAID = ("no machine goes on: web-1: its state is torn; planted: " + 4000 * "x")[:4000] + " (/next ended: exit status: 1)"
# The list that the image and look.c go by too.
DEVICES = sum(
    1
    for line in (Path(__file__).resolve().parents[3] / "raise/image/devices").read_text().splitlines()
    if line and not line.startswith("#")
)
OWN = "raise-first: the server's own system starts beside the machines"
# The dump tool of the server's own system, in the second Linux.
DUMPED = re.compile(r"kdump-tools\[\d+\]: .*saved vmcore in ")
# The kernel's mark for a line about the hardware, and what `raise` says of such a crash.
BROKEN = "[Hardware Error]: "
DIED_OF_IT = "NOT PROTECTED: the dead Linux died of a machine check, and which memory is broken is not known here\n"
MARKS = re.compile(r"look: marked pages whole: kept (\d+), of the dead Linux (\d+)")


def old_memory(text):
    """What is not as it has to be in the words of `server.sh old`."""
    first, _, second = text.partition("old: second\n")
    before, _, first = first.partition("old: first\n")
    areas = re.findall(r"^(0x[0-9a-f]+) (\d+) (.+)$", first, re.M)
    table = re.search(r"^table before the crash (0x[0-9a-f]+)$", before, re.M)
    card = re.search(r"^card (\S+) driver none$", before, re.M)
    if not table or not card:
        return ["no table of devices before the crash, or no card without a driver after it"]
    off = "(8086:10d3) has no driver here and was on the bus: off now"
    found = {
        "the first list is not whole": "\nold: whole\n" in first and off not in first,
        "the table of devices is not where it was": (table[1], "table of devices") in [(at, what) for at, _, what in areas],
        "no ring of commands": any(what == "ring of commands" for *_, what in areas),
        "no log of events": any(what == "log of events" for *_, what in areas),
        "no page tables of the card": any(what.startswith("page tables of ") and card[1] in what for *_, what in areas),
        "the first program left the card on the bus": "bus after the first program: 0" in before,
        "the card did not get the bus back": "bus given back: 1" in first,
        "raise old left the card on the bus": "bus after raise old: 0" in second,
        "raise old did not name the card": f"card {card[1]} {off}\n" in second and "\nold: whole\n" in second,
        "the area cannot be read": "area: 8 of 8 pages as they were marked\n" in second,
        "the hole behind the area was read": re.search(r"^one byte more: 0x[0-9a-f]+ is no address of the dead kernel$", second, re.M),
        "it was read as another build": "\nas another build: the dead kernel is build " in second,
        "it was read as another start": "\nas another start: what is known is from another start of this server\n" in second,
        "it was read after the mark": "\nwith the mark: memory of the dead Linux was given away already: by a test\n" in second,
        # The mark is there for this one: without a name nobody can see it.
        "nameless pages were seen, or never used": re.search(r"^used: pages: read as before$", second, re.M)
        and re.search(r"give: \d+ bytes at 0x[0-9a-f]+: pages$", second, re.M),
    }
    for way in "named", "crash", "added", "managed":
        given = re.search(rf"give: \d+ bytes at (0x[0-9a-f]+): {way}$", second, re.M)
        seen = f"used: {way}: the memory at {given[1] if given else None} was the dead Linux', and this one uses it already\n"
        found[f"{way} memory was not seen"] = given and seen in second
    found |= {
        "raise old did not notice": "raise old then: NOTHING MAY BE GIVEN AWAY: the memory at " in second,
    }
    return [what for what, right in found.items() if not right]


NAMES = "file", "socket", "kvm", "tun", "kept"


# The copy of what the crash path wrote is of this crash, and the module has written over the place itself since.
COPY = "look: the copy of the crash path's room has 16777216 bytes, mode 600, and the number of this crash: 1, the room itself: 0"
REGION = "look: the region of kept memory is there again, with 64 of 64 pages as they were, and {0} of {0} older ones\n"
SECOND = "this Linux is the second one, awake since a crash, and none waits behind it: raise grow makes a place for one, or says why not"
NO_DOG = "there is no watchdog here: when a restart of this server hangs, somebody has to press reset"
HANGS = "hang: planted: this driver's shutdown never returns"
TAKEN = "raise-first: the copy of the crash path's room is taken away"
# A processor that still runs can be at work in /keep, so the first program does not open it.
ALONE = "the kept disk is left alone, so the reasons are on the console only"
ROOM = " MiB of the kept disk are free for what is written now"
REASON = re.compile(r"raise-first: NOT GOING ON: (.+)")


LINE = re.compile(r"look: my line is (.+)")
STUCK = re.compile(r"planted: (\S+) stays on the bus")


def line_wrong(console, boot, machines=True, broken=False):
    """What is not as it has to be on the kernel line of the Linux that looks: a word twice, or one of an older start."""
    words = "".join(LINE.findall(console)[:1]).split()
    names = [word.split("=")[0] for word in words]
    once = ["elfcorehdr", "raise.boot", "maxcpus", "panic"] + ["raise.still"] * machines
    # A server without machines has no region for them, and no place where processors answer.
    # A piece of memory that is broken is named there too, or this Linux would use it.
    areas = (2 if machines else 1) + broken
    return (
        [f"{name} is there {names.count(name)} times" for name in once if names.count(name) != 1]
        + [f"{word} is there twice" for word in sorted(set(words)) if words.count(word) > 1]
        + ([] if f"raise.boot={boot}" in words and names.count("memmap") == areas else ["it is not the line for this crash"])
        + ([] if machines or "raise.still" not in names else ["raise.still is there"])
    )


def not_opened(console):
    """For each of the two programs, as it says when it ends: how often it tried, and how often each name failed."""
    counts = " ".join(rf"{name} (\d+)" for name in NAMES)
    found = re.findall(rf"look: monitor (\w+) ends by signal 15 after (\d+) beats, not opened: {counts}", console)
    return {line[0]: (int(line[1]), dict(zip(NAMES, map(int, line[2:])))) for line in found}


def monitors_wrong(text, console):
    """What is not as it has to be with the two programs beside the server's own system."""
    steps = ["start", "later", "reload", "reexec", "service-start", "service-restart", "service-stop"]
    counts = " ".join(rf"{name} \d+" for name in NAMES)
    found = re.findall(rf"^(\S+) (placed|loose) beats (\d+) {counts} signals (\d+) group (\S*)$", text, re.M)
    ends = not_opened(console)
    wrong = []
    for name, group in [("placed", "/system.slice/still-monitors.service"), ("loose", "/init.scope")]:
        mine = [line for line in found if line[1] == name]
        beats = [int(line[2]) for line in mine]
        if [line[0] for line in mine] != steps or any(b <= a for a, b in zip(beats, beats[1:])):
            wrong.append(f"{name} did not run on through every step")
        if any(line[3] != "0" for line in mine):
            wrong.append(f"{name} got signals")
        # Nobody has put the other one anywhere, so systemd takes it along. This shows that a move would be seen.
        if any(line[4] != group for line in mine):
            wrong.append(f"{name} was in {sorted({line[4] for line in mine})}")
        if name not in ends:
            wrong.append(f"{name} did not end with the server")
        elif any(ends[name][1].values()):
            wrong.append(f"{name} could not open everything")
    return wrong


def load_wrong(folder, by, console):
    """What speaks against that this crash started the image which `by` had loaded, "grow" or "arm" after it."""
    at_load, at_crash = ((folder / name).read_text() for name in ("load.json", "crash.load.json"))
    mark = f"{by}-{folder.name.rpartition('-')[2]}"
    found = {
        "nothing was written down of the load": not at_load.strip() or not at_crash.strip(),
        "raise grow's own load was gone before the crash": by == "grow" and at_load != at_crash,
        "raise arm loaded nothing new": by == "arm" and at_load == at_crash,
        "the kernel did not hold what was loaded": not (folder / "held.txt").read_text().endswith("\nends with 0\n"),
        "it did not wake from that image": f"look: my image is {mark}\n" not in console,
    }
    return [what for what, wrong in found.items() if wrong]


HELD = re.compile(r"^held: (.+): pages (\d+), changed (\d+), written over (\d+), given (\d+)$", re.M)
# This Linux uses the IOMMU's own three itself, with a driver that took them over, and the kept disk has a file system.
IN_USE = "table of devices", "ring of commands", "log of events", "kept keep"
# Who may write a page of these, by the words of grown.py. A round says so since 26 December 2026 ("writers").
WRITERS = {
    "table of devices": {"the entry of a card that this Linux has a driver for"},
    "ring of commands": {"commands of this Linux to its IOMMU"},
    "kept keep": {f"{which} of the file system of /keep" for which in ("the first block", "the journal", "the lists")} | {"a file in /keep"},
}
# The stand-in for a machine that this test makes: its pages, and what virtax's module writes down about it.
STAND_IN, ABOUT_IT, PAGES = "the stand-in of this test", "the module's lists about that stand-in", 64
SINCE = re.compile(r"^since: (.+): pages \d+, changed (\d+)$", re.M)
WROTE = re.compile(r"^wrote: (since|under load|raise grow): (.+?): (\d+) pages, (.+)$", re.M)


def unnamed(text, when, changed, made=False):
    """Pages that are not as they were, and were not written by one who may. `changed` says how many each piece has, `made`
    whether the test made a stand-in for a machine in that time."""
    wrong = []
    for what, number in changed.items():
        told = Counter()
        for time, piece, count, who in WROTE.findall(text):
            if (time, piece) == (when, what):
                told[who] += int(count)
        may = {STAND_IN, ABOUT_IT} if made and what == "kept region" else WRITERS.get(what, set())
        wrong += [f"{what}, {when}: {count} pages changed by {who}" for who, count in told.items() if who not in may]
        if told.total() != number:
            wrong.append(f"{what}, {when}: {number} pages changed, and the writers of {told.total()} are named")
        if made and what == "kept region" and told[STAND_IN] != PAGES:
            wrong.append(f"{told[STAND_IN]} of the {PAGES} pages that this test wrote there were seen, so others may be missing too")
    return wrong


# The most that may stay away, whatever the size of the server. In MiB: the block at address 0, the two at the ends of the
# place that the second Linux woke in, 256 below 4 GiB that go with a place above them, and what the next place takes to be
# in whole blocks. It is right for blocks of 128 MiB, where the firmware has nothing in any further one of them. On a server
# of 15 GiB it is 5 %, and on a smaller one more.
LOST = 128 + 2 * 128 + 256 + 128
# What Linux sets aside for itself, and counts to neither its memory nor the place, is not the same in both of them. In MiB.
OWN_NEEDS = 64
LISTS = re.compile(r"^lists: memory (\d+) kB, place (\d+) kB$", re.M)
LEFT = re.compile(r"^(\d+) MiB at 0x[0-9a-f]+ stay away(?: since an earlier crash)?: .", re.M)
# Every hole that the server's memory had is known since the crash before, so a new one is a mistake of raise grow.
HOLE = re.compile(r"^\d+ MiB at (0x[0-9a-f]+) stay away: a part of it was no memory of the dead Linux$", re.M)


def grown_wrong(text, first, writers):
    """What is not as it has to be after `raise grow`, and what was seen. `first` is what the server's first Linux had."""
    held = {what: tuple(map(int, numbers)) for what, *numbers in HELD.findall(text)}
    came = re.search(r"^came: (\d+) blocks of \d+ MiB, pages (\d+), written over (\d+)$", text, re.M)
    memory = re.search(r"^memory: before (\d+) kB, after (\d+) kB$", text, re.M)
    end = re.search(r"^processors (\d+), the next place:.* : Crash kernel$", text, re.M)
    had = re.search(r"^memory: (\d+) kB, processors (\d+)$", first, re.M)
    then, now = LISTS.search(first), LISTS.search(text)
    moved = re.search(r"^nodes: \d+, blocks of another node than before (\d+)$", text, re.M)
    if not (came and memory and end and had and then and now and "kept region" in held):
        return ["it did not get to its end"], ""
    blocks, got, written = map(int, came.groups())
    grew = int(memory[2]) - int(memory[1])
    part = int(memory[2]) / int(had[1])
    wrong = [f"{what}: {numbers[3]} pages given out" for what, numbers in held.items() if numbers[3]]
    if "\ndoor: 0 wrong\n" not in text or "door: module loaded True, device not there\n" not in first:
        wrong.append("the module's door is not as closed as it has to be")
    if moved is None or moved[1] != "0":
        wrong.append(f"{moved[1] if moved else 'nobody knows how many'} blocks of memory went to another node of the server")
    wrong += [f"{what}: {numbers[2]} pages written over" for what, numbers in held.items() if numbers[2]]
    wrong += [f"{what}: {numbers[1]} pages changed" for what, numbers in held.items() if numbers[1] and what not in IN_USE]
    if writers:
        wrong += unnamed(text, "raise grow", {what: numbers[1] for what, numbers in held.items()})
    if f"\ntoo early: NOT PROTECTED: {SECOND}\n" not in text:
        wrong.append("raise arm before it does not say that raise grow has to come")
    if "\nonce more: it was done already since this Linux started:\n" not in text:
        wrong.append("a second raise grow does not say that it was done already")
    lost = int(had[1]) - int(memory[2]) >> 10
    if lost > LOST:
        wrong.append(f"more than {LOST} MiB stay away")
    # However small the server is, each MiB of it has to be somewhere: in a block that `raise grow` names, or in the place.
    away, larger = int(then[1]) - int(now[1]) >> 10, int(now[2]) - int(then[2]) >> 10
    if lost > away + larger + OWN_NEEDS:
        wrong.append(f"{lost - away - larger} MiB are missing, and no list of the kernel shows where they are")
    if away > sum(map(int, LEFT.findall(text))) + 8:
        wrong.append(f"{away} MiB stay away, and raise grow does not say why")
    if int(end[1]) < int(had[2]) - 1:
        wrong.append(f"{end[1]} processors, and the first Linux had {had[2]}")
    # The kernel's count of its memory and its flags of each new page are two sources, and a page has 4 KiB.
    if min(blocks, got, grew) <= 0:
        wrong.append(f"nothing came: {blocks} blocks, {got} pages, {grew} kB more")
    elif abs(grew - 4 * got) > 0.05 * grew:
        wrong.append(f"{got} new pages, and {grew} kB more memory")
    if written < 0.9 * got:
        wrong.append(f"only {written} of {got} new pages were written over, which shows nothing")
    seen = f", memory {memory[1]} kB, then {memory[2]} kB, {100 * part:.1f} % of the first Linux' and {lost} MiB less, {end[1]} processors"
    return wrong, seen + f", {sum(numbers[0] for numbers in held.values())} pages held back in {len(held)} kinds"


LISTED = re.compile(r"planted: the firmware's list names (0x[0-9a-f]+) for the first image now, and not 0x[0-9a-f]+$", re.M)


# The word that keeps a later Linux from looking for its image there, whether `raise arm` or `raise grow` has loaded it.
NOWHERE = "initrdmem=0,1"


def zeros_wrong(folder, where, console, control):
    """What is not as it has to be in the page that the firmware's list named a place of before the crash, one of the stand-in for
    a machine or a file: every byte is as it was. In the control the 16 bytes from that place on are zeros, and no other byte is
    another one. And what was seen there."""
    if not where:
        return ["without UEFI this control shows nothing"], ""
    words = "".join(LINE.findall(console)[:1]).split()
    if words and words.count(NOWHERE) != (0 if control else 1):
        return [f"{NOWHERE} is there {words.count(NOWHERE)} times"], ""
    planted = re.search(r" zeros=(0x[0-9a-f]+)$", (folder / "zeros.txt").read_text(), re.M)
    if not planted or LISTED.findall(console) != [planted[1]]:
        return ["the firmware's list does not name that place"], ""
    if where == "machine":
        found = re.search(r"^look: its page 7: (.*)$", console, re.M)
        # Without a look, because nothing went on, nobody knows it.
        text = found[1] if found else "others 0" if "look: the region of kept memory is there again" in console else "not looked at"
    else:
        text = (folder / "zeroed.txt").read_text().strip().removeprefix("file: ")
    # Some of the 16 can have been zeros before.
    right = re.fullmatch(r"4096 bytes, others [1-9]\d*, elsewhere 0, zeros from 0x120 on 16", text) if control else (
        re.fullmatch(r"4096 bytes, others 0, elsewhere 0, .*|others 0|not looked at", text))
    place = f"at the place in {'a machine' if where == 'machine' else 'a file'} that the firmware's list names: {text}"
    return [] if right else [f"{'nothing wrote zeros' if control else 'somebody wrote'} there"], place


def written_wrong(text, third):
    """In rounds from before a word kept Linux from it: it writes zeros into one page at its start when the server has UEFI.
    `text` is what the second one said, and `third`."""
    kept = r"^held: what the next Linux writes over: pages 1, changed 0, written over 0, given 0$"
    found = {
        "raise grow did not keep the page that the next Linux writes over": re.search(kept, text, re.M)
        and "\nmarked: 1 pages for the next Linux to write over\n" in text,
        "the third Linux did not write its 16 zeros there, or more than these": re.search(
            r"^written: 16 bytes of that page, from 0x[0-9a-f]+ on, all zeros$", third, re.M),
    }
    return [what for what, right in found.items() if not right]


# So much a second has to go there and back, or the load was none: at least this part of what the same load got from the same
# drive and card before the first crash, and in MiB. A card that QEMU plays is slow, and how slow depends on the computer below.
# Before the crash it runs as long as after it: the computer below takes the first seconds into its own memory.
PART, BUSY = 0.5, 1
WORK = re.compile(r"^busy: (\d+) s, drive (\d+) MiB, network (\d+) MiB there and back, (\d+) pieces wrong$", re.M)


def busy_wrong(text, seconds, first, by, writers):
    """What is not as it has to be after so many seconds of full load on a server that has grown, and what was seen. `first` is
    what the same load said there before the first crash. Before `raise arm` this test makes a stand-in for a machine."""
    held = {what: tuple(map(int, numbers)) for what, *numbers in HELD.findall(text)}
    work, kernel = WORK.search(text), re.search(r"^kernel: (\d+) lines about ", text, re.M)
    usual = WORK.search(first)
    if not (work and kernel and "kept region" in held):
        return ["the load did not get to its end"], ""
    if not usual:
        return ["nobody measured what the same load gets before a crash"], ""
    took, drive, network, broken = map(int, work.groups())
    wrong = []
    if took != seconds:
        wrong.append(f"the load took {took} s")
    of = ""
    for what, done, had in ("drive", drive, usual[2]), ("card", network, usual[3]):
        now, before = done / took, int(had) / int(usual[1])
        of += f", the {what} {now:.1f} MiB a second and {before:.1f} before the first crash"
        if now < max(BUSY, PART * before):
            wrong.append(f"less load on the {what} than before the first crash")
    if int(usual[1]) != seconds:
        wrong.append(f"before the first crash the load took {usual[1]} s")
    if broken:
        wrong.append(f"{broken} pieces came back with other bytes")
    if kernel[1] != "0":
        wrong.append(f"{kernel[1]} lines of the kernel about a refused access, a drive or a card")
    for what, (_, changed, over, given) in held.items():
        if given or over or (changed and what not in IN_USE):
            wrong.append(f"{what}: {changed} pages changed, {over} written over, {given} given out under load")
    if writers:
        since = Counter()
        for what, number in SINCE.findall(text):
            since[what] += int(number)
        if "kept region" not in since:
            wrong.append("nobody looked at the kept region between raise grow and the load")
        wrong += unnamed(text, "since", since, by == "arm")
        wrong += unnamed(text, "under load", {what: numbers[1] for what, numbers in held.items()})
    return wrong, f", {took} s of load with {drive} MiB on the drive and {network} MiB on the card there and back{of}"


def judge(folder):
    """Gives (complete, right, what was seen)."""
    meta = json.loads((folder / "round.json").read_text())
    console = (folder / "console.txt").read_text(errors="replace")
    wakes = [json.loads(line) for line in (folder / "wake.jsonl").read_text().splitlines()]
    kind, deaf = meta["kind"], meta["deaf"]
    # A wrong write may crash Linux without a line about a panic, so both ways to die are counted.
    panics, faults = console.count("Kernel panic - not syncing"), len(FAULT.findall(console))
    died = panics, faults, console.count("BUG: ")
    planted = console.count("planted by a test")
    if FOREIGN.search(console) or FOREIGN.search((folder / "segfaults.txt").read_text(errors="replace")):
        return False, False, "INVALID, programs died of a shadow stack fault before the crash or after it"
    if planted != 1:
        return False, False, f"{planted} planted crashes on the console"
    keeps = meta.get("keeps", "machines")
    # How often the kept disk had been mounted before the crash, and when the server's own system came to it. The rounds
    # without that file are from a first program that opened it in every case.
    mounts = [int(line) for line in (folder / "mounts.txt").read_text().split()] if (folder / "mounts.txt").exists() else None
    if mounts is not None and len(mounts) != 2:
        return False, False, "how often the kept disk was mounted is not known"
    opened = mounts and mounts[1] - mounts[0]
    said = REASON.findall(console)
    alone = mounts is not None and ALONE in said and not wakes
    if alone:
        said.remove(ALONE)
        wakes = [{"keeps": keeps, "went_on": False, "reasons": said, "found": None, "differences": []}
                 | dict.fromkeys(("after_ms", "processors", "asleep", "counter_khz"))]
    if len(wakes) != 1:
        return False, False, f"{len(wakes)} records of a second Linux in /keep"
    wake = wakes[0]
    has_machines = keeps == "machines"
    machines = console.count(f"look: the {keeps} would go on now")
    looks, marks = LOOK.findall(console), MARKS.findall(console)
    seen = f"panics {panics}, faults {faults}, went on {wake['went_on']}, stand-ins for {keeps} {machines}"
    if wake["reasons"]:
        seen += f", reasons: {'; '.join(wake['reasons'])}"
    if looks:
        seen += f", pages written by others {looks[0][0]} of {looks[0][1]}, deaf one counted {looks[0][4]}"
    if marks:
        seen += f", marks kept {marks[0][0]}, dead {marks[0][1]}, own {looks[0][3] if looks else '?'}"
    if mounts is not None:
        seen += f", times the kept disk was opened: {opened}{', and it says that it leaves it alone' if alone else ''}"
    if wake["after_ms"] is not None:
        seen += f", checked {wake['after_ms']} ms after the stop"
    if wake["went_on"] and (len(looks) != 1 or len(marks) != 1):
        return False, False, seen + ", and the look did not end"
    stayed = [int(seconds) for seconds in STAYED.findall(console)]
    if kind.endswith("watchdog"):
        armed = (folder / "watchdogs.txt").read_text()
        if armed.count("/state:active") != 2 or armed.count("/timeout:60") != 2:
            return False, False, "there were no two running watchdogs of 60 s before the crash"
        seen += f", still there {max(stayed, default=0)} s later"
    worked = WORKED.findall(console)
    if kind == "counters":
        # A processor can give its virtual machines no counters. Then the round has nothing that could strike.
        if COUNTS not in (folder / "counters.txt").read_text():
            return False, False, seen + ", and no counters ran before the crash"
        seen += "".join(f", {number} processors worked for {seconds} s" for number, seconds in worked) or ", IT DIED BEFORE ITS WORK WAS DONE"
    switched = 0
    if kind == "switches":
        switched = len(re.findall(r"^> cpuid", (folder / "switched.txt").read_text(), re.M))
        seen += f", {switched} CPUID lines changed by the switches, {len(wake['differences'])} by the second Linux"
    system, uptime = "", 0
    if kind.endswith("system"):
        system = (folder / "system.txt").read_text()
        if OWN not in console:
            return False, False, seen + ", and the server's own system did not start in the second Linux"
        uptime = int(re.search(r"^up for (\d+) s", system, re.M).group(1))
        # The dump tool may have restarted the server before anybody could log in to the second Linux.
        second = "raise.still=" in system and re.search(r"^-r.* /proc/vmcore$", system, re.M)
        gone, dumped = not second or "another Linux" in system, bool(DUMPED.search(console))
        seen += f", its own system: {'a restart took it away' if gone else system.splitlines()[-1]}"
        seen += ", after the dump tool had saved the dead Linux' memory" if dumped else ", no dump tool ran"
    took = None
    if kind.endswith("restart"):
        restart = (folder / "restart.txt").read_text()
        if OWN not in console or "raise.still=" not in restart or HANGS not in console:
            return False, False, seen + ", and no driver of the second Linux hung in a restart"
        if "RebootWatchdogUSec=2min\n" not in restart or not re.search(r"^(i6300ESB timer|iTCO_wdt)$", restart, re.M):
            return True, False, seen + ", and nobody had a watchdog for two minutes there"
        took = re.search(r"^back after (\d+) s$", restart, re.M)
        took = int(took[1]) if took else None
        seen += f", a restart that hung {f'ended after {took} s' if took else 'did not end'}"
        told = [json.loads(line) for line in restart.splitlines() if line.startswith("{")]
        # It knows of this crash, and that a further one would end every machine.
        right = [
            not one["protected"] and SECOND in one["why"] and one["comeback"] and one["crashes"] > 0
            and (one["last_crash"] or {}).get("text") == "it went on in a second Linux"
            for one in told
        ]
        if right != [True, True] or [NO_DOG in one["notes"] for one in told] != [True, False]:
            return True, False, seen + f", and raise status said {told}"
        seen += ", raise status knew all of it"

    unwritten = []
    if meta.get("zeros") or kind == "CONTROL-zeros":
        unwritten, more = zeros_wrong(folder, meta.get("zeros"), console, kind == "CONTROL-zeros")
        seen += "".join(f", {what}" for what in [more, *unwritten] if what)

    missing = []
    if kind == "old":
        text = (folder / "old.txt").read_text()
        missing = old_memory(text)
        if f"leave for the disks of boot {meta['boot']}\n" not in text:
            missing.append("the storage server has no leave to use what this boot kept")
        total = re.search(r"^\d+ areas with \d+ bytes$", text, re.M)
        seen += f", {total[0] if total else 'no areas'} still in use, {'; '.join(missing) or 'each as it has to be'}"

    if kind in ("again", "CONTROL-grow"):
        before = folder if kind == "CONTROL-grow" else folder.parent / folder.name.replace("again", "twice")
        writers = meta.get("writers", 0)
        missing, more = grown_wrong((folder / "further.txt").read_text(), (before / "first.txt").read_text(), writers)
        if kind == "again":
            missing += load_wrong(folder, meta["loaded_by"], console)
            if meta.get("load"):
                usual = (before / "busy.txt").read_text()
                wrong, then = busy_wrong((folder / "busy.txt").read_text(), meta["load"], usual, meta["loaded_by"], writers)
                missing, more = missing + wrong, more + then
            seen += f", into the image of raise {meta['loaded_by']}"
            text = (folder / "third.txt").read_text()
            third, then = grown_wrong(text, (before / "first.txt").read_text(), writers)
            third += [f"at {at} is a hole that the second Linux did not have" for at in HOLE.findall(text)]
            missing += [f"in the third Linux {what}" for what in third]
            more += then.replace(", memory", ", in the third Linux memory")
            if meta.get("uefi") and "zeros" not in meta:
                missing += written_wrong((folder / "further.txt").read_text(), text)
                more += ", with UEFI"
        seen += more + "".join(f", {what}" for what in missing)

    if kind == "memory":
        text = (folder / "further.txt").read_text()
        sizes = re.findall(r"^MemTotal: +(\d+) kB$", text, re.M)
        missing = [
            what
            for what, wrong in {
                "it did not die of broken memory": "Kernel panic - not syncing: Fatal " not in console or BROKEN not in console,
                "raise grow did not say why it takes nothing, or raise loaded did not": text.count(DIED_OF_IT) != 2,
                "this Linux has another size than before": len(sizes) != 3 or len(set(sizes)) != 1,
            }.items()
            if wrong
        ]
        seen += f", {'; '.join(missing) or 'raise grow took nothing back'}"

    if kind.endswith("monitors"):
        if OWN not in console:
            return False, False, seen + ", and the server's own system did not start in the second Linux"
        missing = monitors_wrong((folder / "monitors.txt").read_text(), console)
        for name, (tries, failed) in sorted(not_opened(console).items()):
            seen += f", {name} tried {tries} times and could not open " + " ".join(f"{one} {failed[one]}" for one in NAMES)
        seen += f", {'; '.join(missing) or 'both ran on beside the own system'}"

    # The server's own system is told why it starts again, but not while somebody else may still write to its drive.
    # What is kept is for root alone, also what a second Linux has made, which has no unit that says so.
    modes = (folder / "modes.txt").read_text().split()
    # Where every second Linux so far left it alone, there is no list of them.
    closed = modes == ["700", "700", "600"] or (alone and modes == ["700", "700"])
    told = [json.loads(line) for line in (folder / "last.json").read_text().splitlines()]
    told = [last for last in told if last["boot"] == meta["boot"]]
    unsafe = wake["processors"] is None or kind in ("stranger", "stuck", "CONTROL-cards", "CONTROL-watchdog")
    why = "; ".join(wake["reasons"]) or (SAID if kind == "words" else "/next did not mount the server's own system on /real")
    right_told = told == ([] if OWN in console or unsafe else [{"boot": meta["boot"], "utc": wake["utc"], "why": why}])
    seen += f", {'the reason is on' if told else 'no reason on'} its own drive" + ("" if right_told else " and should not be so")

    silent = [
        f"processor {deaf} (APIC {deaf}) did not answer the stop"
        if has_machines
        # Without the module nobody knows which one it is.
        else f"1 of {meta['processors']} processors did not answer the stop"
    ]
    # The module may write into kept memory only when nothing speaks against going on.
    late_no = "layout", "unused"
    refused = not wake["went_on"] and machines == 0 and wake["found"] is None and (TAKEN in console) == (kind in late_no)
    # Beside a processor that still runs nobody opens the kept disk. The other kinds show that this count sees it.
    still_runs = refused and wake["reasons"] == silent and (mounts is None or (alone and opened == 0 and ROOM not in console))
    whole = wake["went_on"] and machines == 1 and not wake["reasons"] and wake["processors"] == meta["processors"]
    # Every later Linux has the number of the first one, and does not add an error of its own.
    khz, counter = meta["khz"], wake["counter_khz"]
    if wake.get("keeps", "machines") != keeps:
        seen += f", it was judged as a server that keeps {wake['keeps']}"
        whole = refused = False
    measured = [int(line) for line in (folder / "measured.txt").read_text().split()]
    if kind == "CONTROL-clock":
        handed_on = khz is None
    elif not has_machines:
        # There are no clocks of machines that could go wrong, and no KVM that says how fast the counter runs.
        handed_on = counter is None
    else:
        handed_on = khz is not None and counter == khz
    if kind == "switches":
        handed_on = handed_on and measured == [khz]
    if kind == "again":
        before = json.loads((folder.parent / folder.name.replace("again", "twice") / "round.json").read_text())
        handed_on = handed_on and before["khz"] == khz
    whole = whole and handed_on and opened in (None, 1)
    if measured or not handed_on:
        seen += f", counter measured {measured} kHz, handed on {khz}, used {counter}"
    others = deaf_one = 0
    if looks:
        others, deaf_one = int(looks[0][0]), int(looks[0][4])
        found = wake["found"] or {"regions": 0, "layers": 0, "bytes": 0}
        # What was kept over one crash is there after the next one too.
        older = 1 if kind == "again" else 0
        if has_machines:
            whole = whole and found["regions"] == found["layers"] == older + 1 and found["bytes"] >= 64 * 4096 * (older + 1)
            # The control writes into one of its pages.
            pages = 63 if kind == "CONTROL-zeros" and meta.get("zeros") == "machine" else 64
            whole = whole and REGION.format(older).replace("with 64 of", f"with {pages} of") in console and console.count(COPY) == 1
            whole = whole and f"look: {DEVICES} devices of machines work\n" in console
        else:
            whole = whole and wake["found"] is None
        # Processor 0 is the one that the server started with. It sleeps from the first crash on that is not on it. The
        # second Linux counts from the one that had the crash, so after a crash on 0 its processor 0 is the same one.
        chosen = [meta["crash"]]
        if kind == "again":
            chosen.append(json.loads((folder.parent / folder.name.replace("again", "twice") / "round.json").read_text())["crash"])
        whole = whole and wake["asleep"] == (0 if any(chosen) else None)
        bad_line = line_wrong(console, meta["boot"], has_machines, meta.get("hole", False))
        whole = whole and not bad_line
        seen += "".join(f", its line: {what}" for what in bad_line)
        whole = whole and others == 0 and deaf_one == 0 and looks[0][3] == "1000" and marks[0] == ("1000", "1000")
    right = {
        "whole": lambda: whole,
        "oops": lambda: whole,
        "program": lambda: whole,
        "memory": lambda: whole and OWN in console and not missing,
        "words": lambda: whole,
        "counters": lambda: whole and worked == [(str(meta["processors"] - (wake["asleep"] is not None)), "40")],
        "twice": lambda: whole and OWN in console,
        "again": lambda: whole and not missing,
        "less": lambda: whole and wake["processors"] == 3,
        "deaf": lambda: still_runs,
        "late": lambda: whole or still_runs,
        "switches": lambda: whole and wake["differences"] == [] and switched > 0,
        "other": lambda: refused
        and len(wake["reasons"]) == 1
        and wake["reasons"][0].startswith("the processor is not the same for machines as before the crash")
        and any(line.startswith("only before the crash: cpuid") for line in wake["differences"]),
        "layout": lambda: refused
        and len(wake["reasons"]) == 1
        and wake["reasons"][0].endswith("the kernel that crashed had it laid out in another way"),
        "unused": lambda: refused
        and wake["reasons"] == ["virtax's module found nothing of the dead Linux in the kept memory"],
        "device": lambda: refused and wake["reasons"] == ["there is no /dev/vhost-net, which machines need"],
        "watchdog": lambda: whole and max(stayed, default=0) == 170,
        "system": lambda: whole and not gone and not dumped and "masked" in system.split() and uptime >= 600,
        "restart": lambda: whole and took is not None and 110 <= took <= 330,
        "old": lambda: whole and not missing,
        "monitors": lambda: whole and OWN in console and not missing,
        "disks": lambda: refused
        and wake["reasons"] == [f"the disks in /keep/storage were kept by boot another-boot, and boot {meta['boot']} crashed"],
        "stranger": lambda: refused
        and len(wake["reasons"]) == 1
        and "(1234:11e8) may write into memory and is not on the list" in wake["reasons"][0],
        "stuck": lambda: refused
        and len(wake["reasons"]) == 1
        and [re.sub(r" \(\S+\) ", " ", reason) for reason in wake["reasons"]]
        == [f"card {card} does not leave the bus" for card in STUCK.findall(console)],
        # The two that have to go wrong.
        "CONTROL-deaf": lambda: wake["went_on"] and wake["reasons"] == silent and others > 0 and deaf_one > 0 and opened in (None, 1),
        "CONTROL-cards": lambda: wake["went_on"] and not wake["reasons"] and others > 0 and deaf_one == 0,
        "CONTROL-clock": lambda: whole and len(measured) == 1 and counter not in (None, measured[0]),
        "CONTROL-watchdog": lambda: whole and 0 < max(stayed, default=0) <= 60,
        # Each name was there before the change, so it has to fail less often than it was tried.
        "CONTROL-monitors": lambda: whole
        and OWN in console
        and sorted(not_opened(console)) == ["loose", "placed"]
        and all(0 < count < tries for tries, failed in not_opened(console).values() for count in failed.values()),
        "CONTROL-grow": lambda: whole
        and any("page tables: " in what and "given out" in what for what in missing)
        and any("page tables: " in what and "written over" in what for what in missing),
        "CONTROL-zeros": lambda: whole,
        "CONTROL-system": lambda: whole and gone and dumped,
        "CONTROL-restart": lambda: whole and took is None,
    }[kind]()
    if not closed:
        seen += ", OTHERS THAN ROOT GET AT WHAT IS KEPT"
    return True, right and right_told and closed and not unwritten and died == ((0, 1, 1) if kind in ("oops", "program") else (1, 0, 0)), seen


def main():
    kinds, code = {}, 0
    for folder in map(Path, sys.argv[1:]):
        try:
            complete, right, seen = judge(folder)
        except (OSError, ValueError, KeyError, IndexError) as error:
            complete, right, seen = False, False, f"cannot be read: {error!r}"
        word = "as it has to be" if right else "WRONG" if complete else "INCOMPLETE"
        print(f"{folder.name}: {word}: {seen}")
        count = kinds.setdefault(folder.name.rsplit("-", 1)[0], [0, 0, 0])
        count[0 if right else 1 if complete else 2] += 1
        code = max(code, 0 if right else 1 if complete else 2)
    if len(sys.argv) > 2:
        for kind, (right, wrong, incomplete) in sorted(kinds.items()):
            print(f"TOTAL {kind}: {right} as it has to be, {wrong} wrong, {incomplete} not complete")
    if not kinds:
        print("no rounds")
        code = 2
    sys.exit(code)


main()
