#!/usr/bin/env python3
"""Does the whole machine go on after a crash of its server: each of its processors, and each queue of its card?

One connection that goes on does not show a processor or a queue that stands still: the others do the work. So that this is seen, a
program in the machine (deaf_guest.py) counts on each processor, and this asks it from outside with many new connections. It
needs nothing but Python and the address: no login to the server, and nothing of the round beside which it runs.

deaf.py program                    the program for a machine that runs already and has Python. It goes on by itself, at port 8081:
                                     vx machine exec <machine> --no-terminal -- python3 -I -c "$(python3 -I deaf.py program)"
                                     vx port allocate ports tcp --to <machine>:eth0:8081 --from <your address>
                                   Without --from virtax lets every address reach the port, whatever the server's own firewall says
deaf.py ask <host> <port> <file> <seconds>...   a look at each of these times from now on, and not before 5 s after the one before it. A
                                   look is 16 new connections for each processor of the machine, all at once and each from another
                                   port, so that every queue of the card gets some. Each is told all counts. SIGTERM ends it before
                                   the next look. Exit code 1 if nothing was answered at one of them
deaf.py ask <host> <port> <file> each <seconds>   one look after the other, until SIGTERM
deaf.py check <file> <crash>       what the looks show. <crash> is when the server crashed, in ns of CLOCK_MONOTONIC_RAW of the
                                   computer that asked. Exit code: 0 the WHOLE machine goes on, 1 it STARTED ANEW, is SILENT, WAS
                                   SILENT after it had answered again, or is HALF DEAF, 2 INCOMPLETE: nothing was asked, or too little
"""
import itertools
import json
import pathlib
import queue
import signal
import socket
import sys
import threading
import time

# The door of deaf_guest.py in the machine.
DOOR = 8081
# So many new connections for each processor. That none of them comes in at one of the queues has a chance of about 1 in 9 million.
MANY = 16
# Linux asks for a connection at 0, 1, 3 and 7 seconds, always at the same queue. A machine that is only slow answers one of them.
PATIENCE = 10
# While nothing at all is answered, a look tries again for so long: the program may be about to start, or something is slow.
LONG = 30
# A count that is the same for so long stands still: a processor with a timer counts about 50 in this time.
STILL = 5
# For so long after the order to crash an answer can be one of the dying Linux: in the rounds of results/github-ours that one answered
# for up to 0.54 s, and the second Linux 3.07 s after the order at the earliest.
DYING = 2
# What the looks can say of a machine, and the exit code for it.
WORDS = {"WHOLE": 0, "STARTED ANEW": 1, "SILENT": 1, "WAS SILENT": 1, "HALF DEAF": 1, "INCOMPLETE": 2}


def now():
    return time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)


def once(host, port):
    """One new connection: its own port, how long it took in ms or None, and what the machine said or why there was nothing."""
    began, own = time.monotonic(), None
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.settimeout(PATIENCE)
            s.connect((host, port))
            own = s.getsockname()[1]
            with s.makefile("rb") as f:
                said = json.loads(f.readline())
        return own, round((time.monotonic() - began) * 1000, 1), said
    except (OSError, ValueError) as error:
        return own, None, f"{type(error).__name__}: {error}"


def look(host, port):
    """The first answer says how many processors there are, and so how many connections come after it."""
    asked, answers, new, said, at, tries = now(), queue.SimpleQueue(), [], None, None, 0

    def more(many):
        for _ in range(many):
            threading.Thread(target=lambda: answers.put((*once(host, port), now())), daemon=True).start()
        return many

    while not said and (not tries or now() - asked < LONG * 1e9):
        time.sleep(min(tries, 1))
        tries, new, open_yet = tries + 1, [], more(MANY)
        while open_yet:
            own, took, what, when = answers.get()
            open_yet -= 1
            if took is not None and said is None:
                said, at = what, when
                open_yet += more(MANY * (len(said["processors"]) - 1))
            new.append([own, took, what["came_in"] if took is not None else what])
    return {"asked_ns": asked, "ns": at or now(), "said": said, "tries": tries, "new": new}


def ask(host, port, path, times):
    """True if something was answered at each look."""
    began, over, last, good = time.monotonic(), [], None, True
    signal.signal(signal.SIGTERM, lambda *_: over.append(True))
    each = float(times[1]) if times[0] == "each" else None
    ahead = map(float, times) if each is None else itertools.count(0, each)
    with open(path, "a", buffering=1) as out:
        for at in ahead:
            while not over and (time.monotonic() - began < at or last and now() - last < (STILL + 0.5) * 1e9):
                time.sleep(0.05)
            if over:
                break
            row = look(host, port)
            last, good = row["ns"], good and bool(row["said"])
            out.write(json.dumps(row) + "\n")
    return good


def named(processors):
    processors = sorted(set(map(str, processors)))
    return ("processor " if len(processors) == 1 else "processors ") + ", ".join(processors)


def still(looks):
    """The processors that did not count for STILL seconds, each with the first and the last look that found it so. None if no two looks
    can say it: they have to be so far apart, and at a machine that did not start anew in between."""
    pairs = [(a, b) for a, b in zip(looks, looks[1:]) if a["said"]["boot"] == b["said"]["boot"] and b["asked_ns"] - a["ns"] >= STILL * 1e9]
    if not pairs:
        return None
    found = {}
    for a, b in pairs:
        was, is_ = counts(a), counts(b)
        for processor in was:
            if is_.get(processor) == was[processor]:
                found[processor] = found.get(processor, (a,))[0], b
    return found


def counts(look):
    return dict(zip(look["said"]["processors"], look["said"]["counts"], strict=True))


def silences(looks):
    """From when to when nothing was answered in these looks, of which the last one was. One that was answered only after PATIENCE is such
    a time too: by then all of its first connections had got no answer."""
    found, since = [], None
    for x in looks:
        if since is None and (not x["said"] or x["ns"] - x["asked_ns"] >= PATIENCE * 1e9):
            since = x["asked_ns"]
        if since is not None and x["said"]:
            found.append((since, x["ns"]))
            since = None
    return found


def refused(look):
    return sum(took is None for _, took, _ in look["new"])


def came_in(looks):
    return named(what for x in looks for _, took, what in x["new"] if took is not None)


def judge(looks, crash, anew=False, calm=False, timed=False):
    """One of WORDS, and what there is to say. With `anew` the machine is one that has to start anew, because its server has nothing
    that keeps it. Then it is the new one that has to be whole. `calm`: nothing crashed at that moment. `timed`: somebody else measured
    when it was back, and finer than these looks can, which are seconds apart."""
    def at(when):
        return f"{(when - crash) / 1e9:.0f} s"

    def after(look):
        return at(look["ns"])

    early = [x for x in looks if x["ns"] < crash]
    before = [x for x in early if x["said"]]
    later = [x for x in looks if x["asked_ns"] > crash and (calm or not x["said"] or x["ns"] >= crash + DYING * 1e9)]
    there = [x for x in later if x["said"]]
    if not before:
        return "INCOMPLETE", "no look before the crash had an answer"
    if not later:
        return "INCOMPLETE", "there was no look after the crash"
    # What it lost is lost, however the machine was before.
    other = [x for x in there if x["said"]["boot"] != before[-1]["said"]["boot"]]
    if other and not anew:
        return "STARTED ANEW", f"the machine that answered {after(other[0])} after the crash has another boot id than the one before it"
    if not later[-1]["said"]:
        silent = later[later.index(there[-1]) + 1:] if there else later
        return "SILENT", (f"none of {MANY * sum(x['tries'] for x in silent)} new connections to the machine was answered "
                          f"{'any more ' if there else ''}from {at(silent[0]['asked_ns'])} to {after(silent[-1])} after the crash")
    # Until its first answer the machine is on its way back, also when that look had asked for long.
    back = later.index(there[0])
    if gaps := silences(later[back + 1:]):
        since, until = max(gaps, key=lambda gap: gap[1] - gap[0])
        return "WAS SILENT", (f"the machine was back {after(there[0])} after the crash, and then answered nothing from {at(since)} to {at(until)} after it"
                              + (f", the longest of {len(gaps)} such times" if len(gaps) > 1 else ""))
    chain = there if anew else before[-1:] + there
    for a, b in zip(chain, chain[1:]):
        if a["said"]["boot"] == b["said"]["boot"] and any(counts(b).get(x, count) < count for x, count in counts(a).items()):
            return "STARTED ANEW", f"the program in the machine had counted further before than {after(b)} after the crash, so it is another one now"
    if silences(early[early.index(before[0]) + 1:early.index(before[-1]) + 1]) or not early[-1]["said"]:
        return "INCOMPLETE", "the machine was silent before the crash already"
    was = still(before)
    # One look is enough here if each processor has counted by then: the program began in this very machine.
    if was is None and not all(before[-1]["said"]["counts"]):
        return "INCOMPLETE", f"{len(before)} looks before the crash, and none of them says that each processor counted"
    if was:
        return "INCOMPLETE", f"{named(was)} of the machine did not count before the crash already"
    if all(map(refused, before[-2:])):
        return "INCOMPLETE", f"{refused(before[-1])} of {len(before[-1]['new'])} new connections got no answer before the crash already"
    had = {processor for x in before for processor in counts(x)}
    if gone := had - counts(before[-1]).keys():
        return "INCOMPLETE", f"{named(gone)} of the machine was gone before the crash already"
    for x in there:
        if gone := had - counts(x).keys():
            return "HALF DEAF", (f"{named(gone)} of the machine {'is' if len(gone) == 1 else 'are'} gone: "
                                 f"it had {len(had)} before the crash and {len(counts(x))} {after(x)} after it")
    is_ = still(there)
    if is_ is None:
        return "INCOMPLETE", f"{len(there)} looks after the crash, and no two of them {STILL} s apart at one machine"
    if is_:
        a, b = next(iter(is_.values()))
        return "HALF DEAF", (f"{named(is_)} of the machine gets no timer any more: its count stood still from {after(a)} to {after(b)} after the crash, "
                             "while the machine answered")
    # One look alone can meet a moment in which something else was slow.
    for two in reversed(list(zip(later[back:], later[back + 1:]))):
        if all(map(refused, two)):
            when = "gets no interrupt any more" if two[1] is later[-1] else "got no interrupt for a while"
            return "HALF DEAF", (f"a queue of the machine's card {when}: " + " and ".join(f"{refused(x)} of {len(x['new'])}" for x in two)
                                 + f" new connections got no answer {' and '.join(map(after, two))} after the crash, and the others came in on {came_in(two)}")
    new, lost = sum(len(x["new"]) for x in there), sum(map(refused, there))
    first, now_ = (x[-1]["said"]["interrupts"] for x in (before, there))
    moved = [f"{name} comes at processor {now_[name]['to']} now and came at {first[name]['to']} before"
             for name in now_ if name in first and now_[name].get("to") != first[name].get("to")]
    # They count on after the last look too, so this is when we looked and not when they stopped.
    return "WHOLE", (f"each of the machine's {len(had)} processors was still counting when we last looked, {'' if calm else after(there[-1]) + ' after the crash, '}and "
                     f"{new - lost} of {new} new connections were answered, which came in on {came_in(there)}"
                     + ("" if calm or timed else f"; it was back {after(there[0])} after the crash at the latest" + (f", and {back} looks before that got no answer" if back else ""))
                     + "".join(f"; {x}" for x in moved))


def read(path):
    """The looks of a file. One that was broken off in the middle of a line is not whole, and what is missing could say anything."""
    looks = []
    for number, line in enumerate(pathlib.Path(path).read_text().splitlines(), 1):
        try:
            looks.append(json.loads(line))
        except ValueError:
            raise ValueError(f"line {number} of {pathlib.Path(path).name} is broken off") from None
    return looks


def check(path, crash, **kind):
    """What the looks of a file say. A file that cannot be read says nothing of the machine: with an error of its own Python would end
    with the exit code that a bad machine has."""
    try:
        return judge(read(path), int(crash), **kind)
    except Exception as error:
        return "INCOMPLETE", f"the looks cannot be judged: {type(error).__name__}: {error}"


if __name__ == "__main__":
    words = sys.argv[1:]
    if words[:1] == ["ask"] and len(words) >= 5:
        sys.exit(not ask(words[1], int(words[2]), words[3], words[4:]))
    elif words == ["program"]:
        print(pathlib.Path(__file__).with_name("deaf_guest.py").read_text() + f"alone({DOOR})")
    elif words[:1] == ["check"] and len(words) == 3:
        word, said = check(words[1], words[2])
        print(f"{word}: {said}")
        sys.exit(WORDS[word])
    else:
        print(__doc__, file=sys.stderr)
        sys.exit(2)
