"""Seeded external faults. A marker from an earlier boot cannot count."""
from hashlib import sha256
import os
import json
from pathlib import Path
import random
import re
import secrets
import time

if __package__:
    from .witness import BOOT, Missing, clock, unique_fields
else:
    from witness import BOOT, Missing, clock, unique_fields

HERE = Path(__file__).resolve().parent
HEARD = 10  # seconds. In that time the server's console shows what is said to it, also over a network.


def catalog():
    want, name = (HERE / "plan.sha256").read_text().split()
    raw = (HERE / "cases.json").read_bytes()
    if name != "cases.json" or sha256(raw).hexdigest() != want:
        raise ValueError("input checksum")
    cases = json.loads(raw, object_pairs_hook=unique_fields)
    verify_barriers(cases)
    return cases


def new_seeds(rounds):
    return [secrets.randbelow(2**31 - 1) + 1 for _ in range(rounds)]


def verify_barriers(cases, claimed=()):
    seen = set()
    for row in cases["barriers"]:
        name, state, owner = row["name"], row["state"], row["owner"]
        if state not in ("planned", "built") or name in seen or not owner:
            raise ValueError("barrier")
        seen.add(name)
        if state == "built" and not callable(BARRIERS.get(name)):
            raise ValueError("missing barrier " + name)
        if state == "planned" and owner in claimed:
            raise ValueError("planned barrier " + name)
    if not seen or not BARRIERS.keys() <= seen:
        raise ValueError("missing catalog entry")


SUITES = {"A": ("cases", ["live", "panic", "restart"]), "S": ("silent", ["cut", "stopped"])}


def schedule(cases, seeds, takeover=False, suite="A", start=1):
    """One round for each seed. The seed gives the order of the cases and the pause before each event,
    the number of the round says who speaks first. So a judge can work out any round again.
    With `takeover` the server holds a second Linux of ours. Then a crash has to be survived.
    Suite S has the rounds in which nothing crashes and no answer comes."""
    key, names = SUITES[suite]
    if sorted(item["name"] for item in cases[key]) != names:
        raise ValueError("incomplete or duplicate control coverage")
    if (not seeds or len(set(seeds)) != len(seeds)
            or any(type(n) is not int or n <= 0 for n in [start, *seeds])):
        raise ValueError("seeds")
    for number, seed in enumerate(seeds, start):
        rng = random.Random(seed)
        ordered = cases[key].copy()
        rng.shuffle(ordered)
        for item in ordered:
            answer = item.get("takeover", item) if takeover else item
            yield dict(case=item["name"], expected=answer["expected"], reason=answer["reason"],
                       takeover=takeover, seed=seed, first=("guest", "caller")[number % 2],
                       round=number, delay_ms=rng.randint(10, 100))


def started(rig):
    """The boot ID of the server, and how long its Linux runs already, in ms."""
    lines = rig.call("ssh", "cat /proc/sys/kernel/random/boot_id "
                     "/sys/module/kernel/parameters/crash_kexec_post_notifiers /proc/uptime",
                     timeout=10).splitlines()
    if len(lines) != 3 or lines[1] not in ("N", "0"):
        raise ValueError("missing or enabled crash post notifiers")
    if not BOOT.fullmatch(lines[0]):
        raise ValueError("server boot ID")
    return lines[0], int(float(lines[2].split()[0]) * 1000)


def boot(rig):
    return started(rig)[0]


PREFIX = r"^(?:<\d+>)?(?:\[\s*\d+(?:\.\d+)?\]\s*)?"
MARK = re.compile(PREFIX + r"as-you-were round ([0-9a-f]{32})$")
PANIC = re.compile(PREFIX + r"Kernel panic - not syncing: sysrq triggered crash$")
DIRECT = re.compile(PREFIX + r"(?:Oops\b|BUG:)")
LOCKUP = re.compile(PREFIX + r"(?:NMI )?watchdog: (?:BUG: soft lockup|(?:CPU\d+: )?Watchdog detected hard LOCKUP)")
ANY = re.compile(PREFIX + r"Kernel panic.*")
START = re.compile(PREFIX + r"Linux version (\S+)")
CMD = re.compile(PREFIX + r"Kernel command line: ")
CORE = re.compile(r"(?:^|\s)(elfcorehdr=(?:(?:0x)?[0-9a-fA-F]+[KMG]?@)?"
                  r"(?:0x)?0*[1-9a-fA-F][0-9a-fA-F]*[KMG]?)(?=\s|$)")


class Life:
    """What one Linux wrote on the server's console, as far as it matters here."""

    def __init__(self, start=None, release=None):
        self.release = release
        self.lines = [start] if start else []
        self.crashes = []
        self.marks = {}  # The names of rounds that it said before it crashed, each with its line.
        self.record = False  # Was it started by a crash, with the record of it?


def lives(console):
    """One for each Linux that ran since the order to crash. The first one is the one that had to die."""
    found = [Life()]
    for s in console.replace("\r", "").splitlines():
        life = found[-1]
        if m := START.match(s):
            found.append(Life(m[0], m[1]))
        elif m := CMD.match(s):
            # The other arguments can include private endpoints.
            tokens = CORE.findall(s)
            life.record |= len(tokens) == 1
            life.lines.append(m[0] + " ".join(tokens))
        elif m := MARK.match(s):
            if not life.crashes:
                life.marks[m[1]] = m[0]
        elif m := ANY.match(s) or LOCKUP.match(s) or DIRECT.match(s):
            life.crashes.append(m[0])
            life.lines.append(m[0])
    return found


def planted_line(ran):
    """The line that shows the planted crash. An Oops alone can leave its Linux alive, so there the
    start of another one with the record of the crash has to follow."""
    panics = [s for s in ran[0].crashes if ANY.match(s)]
    if panics:
        if len(panics) == 1 and PANIC.fullmatch(panics[0]):
            return panics[0]
        raise ValueError("unexpected panic")
    if not ran[0].crashes or len(ran) < 2 or not ran[1].record:
        raise ValueError("missing crash")
    return ran[0].crashes[0]


def crash_lines(console):
    """The excerpt that goes into the record: the name of the round, the planted crash, and what came
    after it."""
    ran = lives(console)
    line = planted_line(ran)
    return [*ran[0].marks.values(), line] + [s for life in ran[1:] for s in life.lines]


def second_look(rig, w, talk):
    """A request on its way is given up early for one reason only: the guest has started anew."""
    while talk.join(1) or talk.is_alive():
        try:
            found = rig.inspection(5)
        except (OSError, ValueError, Missing):
            found = None  # Nothing answers yet, or the guest still waits on the old connection.
        if found and found["boot"] != w.identity["boot"]:
            w.over.set()
            return found
    return None


def say(rig, offset, ident):
    """The server says the random name of this round on its own console. So what is read there comes
    from this server, and a crash of it would be heard."""
    rig.call("ssh", f"echo '<1>as-you-were round {ident}' > /dev/kmsg", timeout=10)
    end = time.monotonic() + HEARD
    while ident not in lives(rig.call("console", "--from", str(offset), timeout=10))[0].marks:
        if time.monotonic() > end:
            raise RuntimeError("the server's console does not show what the server says")
        time.sleep(0.1)


def random_panic(rig, w, prior, ident):
    """Crash the server while numbered requests run. Returns the look that showed a new start."""
    print(f"planted crash on server {rig.number}, {rig.kind}", flush=True)
    offset = int(rig.call("console", "--size", timeout=5))
    say(rig, offset, ident)
    w.mark("dispatch", dict(event_id=ident, offset=offset, server=int(rig.number)))
    at = clock()
    # The control connection is another one. No unanswered message is sent again and no
    # connection of the witness is replaced.
    with w.traffic() as talk:
        try:
            reply = rig.call("crash", "--restart", "2", timeout=30)
        except RuntimeError:
            # A direct jump has no panic for the driver, and of a line that is just being printed it can
            # have read a part only.
            fresh = rig.call("console", "--from", str(offset), timeout=10)
            if not re.search(PREFIX + r"sysrq: Trigger a crash", fresh, re.M):
                raise
            line = planted_line(lives(fresh))
            reply = (f"console_from={offset}\nasked_ns={at}\nboot_before={prior}\npanic={line}\n"
                     "planted=sysrq\nclock_source=dispatch\nseen_by=search\n")
        crashed(rig, w, prior, ident, offset, at, w.elapsed(), reply)
        w.enough.set()
        return second_look(rig, w, talk)


def excerpt(rig, w, offset):
    console = rig.call("console", "--from", str(offset), timeout=10)
    lines = crash_lines(console)
    log = w.path / f"console-{rig.number}.log"
    fresh = log.with_suffix(".new")
    with fresh.open("w") as f:
        f.write("\n".join(lines) + "\n")
        f.flush()
        os.fsync(f.fileno())
    fresh.replace(log)
    return planted_line(lives(console))


def crashed(rig, w, prior, ident, offset, at, seen, reply):
    fields = dict(s.split("=", 1) for s in reply.splitlines() if "=" in s)
    start = int(fields["console_from"])
    asked = int(fields["asked_ns"])
    if "seen_ns" in fields:  # A driver that had more to wait for says when it saw this crash.
        if not asked <= int(fields["seen_ns"]) <= clock():
            raise ValueError("unmatched sight")
        seen = (int(fields["seen_ns"]) - w.start) // 1_000_000
    if (start < offset or fields["boot_before"] != prior or fields["planted"] != "sysrq"
            or not at <= asked <= clock()):
        raise ValueError("unmatched dispatch")
    about = dict(server=int(rig.number), event_id=ident)
    line = excerpt(rig, w, offset)
    if PANIC.fullmatch(line) and fields.get("panic") != line:
        raise ValueError("missing fresh panic")
    # The line was there at seen_ms, the order to crash went out at asked_ms. The line is not the end:
    # the processor that prints it stops the others only afterwards, and until then the guest runs on.
    # The driver answers as soon as the line is there. After a search it can be there for longer.
    w.mark("panic", dict(**about, console_from=start, asked_ns=asked,
           asked_ms=(asked - w.start) // 1_000_000, seen_ms=seen,
           seen_by=fields.get("seen_by", "driver"), hits=1,
           clock_source=fields.get("clock_source", "server driver"),
           line=line, console=f"console-{rig.number}.log", planted="sysrq"))
    rig.call("wait", timeout=120)
    excerpt(rig, w, offset)
    second = rig.second()
    if second:
        w.mark("second_linux", dict(**about, **second))
    after, up = started(rig)
    if after == prior:
        raise ValueError("kernel did not change")
    w.mark("kernel_changed", dict(**about, before=prior, after=after, up_ms=up))


BARRIERS = {"random_panic": random_panic}
