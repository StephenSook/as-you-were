"""Seeded external faults. A marker from an earlier boot cannot count."""
from hashlib import sha256
import os
import json
from pathlib import Path
import random
import re

if __package__:
    from .witness import BOOT, Missing, clock, unique_fields
else:
    from witness import BOOT, Missing, clock, unique_fields

HERE = Path(__file__).resolve().parent


def catalog():
    records = {}
    for line in (HERE / "plan.sha256").read_text().splitlines():
        want, name = line.split()
        if name not in {"cases.json", "seeds.json"} or name in records:
            raise ValueError("input name")
        raw = (HERE / name).read_bytes()
        if sha256(raw).hexdigest() != want:
            raise ValueError("input checksum")
        records[name] = json.loads(raw, object_pairs_hook=unique_fields)
    if len(records) != 2:
        raise ValueError("missing input checksum")
    cases, seeds = records["cases.json"], records["seeds.json"]
    if not seeds or len(set(seeds)) != len(seeds) or any(type(s) is not int or s <= 0 for s in seeds):
        raise ValueError("seeds")
    verify_barriers(cases)
    return cases, seeds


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


def schedule(cases, seeds, rounds, takeover=False, suite="A"):
    """With `takeover` the server holds a second Linux of ours. Then a crash has to be survived.
    Suite S has the rounds in which nothing crashes and no answer comes."""
    key, names = SUITES[suite]
    if sorted(item["name"] for item in cases[key]) != names:
        raise ValueError("incomplete or duplicate control coverage")
    if not 0 < rounds <= len(seeds):
        raise ValueError("rounds exceed seed list")
    for i, seed in enumerate(seeds[:rounds]):
        rng = random.Random(seed)
        ordered = cases[key].copy()
        rng.shuffle(ordered)
        for item in ordered:
            answer = item.get("takeover", item) if takeover else item
            yield dict(case=item["name"], expected=answer["expected"], reason=answer["reason"],
                       takeover=takeover, seed=seed, first=("caller", "guest")[i % 2],
                       round=i + 1, delay_ms=rng.randint(10, 100))


def boot(rig):
    lines = rig.call("ssh", "cat /proc/sys/kernel/random/boot_id "
                     "/sys/module/kernel/parameters/crash_kexec_post_notifiers",
                     timeout=10).splitlines()
    if len(lines) != 2 or lines[1] not in ("N", "0"):
        raise ValueError("missing or enabled crash post notifiers")
    value = lines[0]
    if not BOOT.fullmatch(value):
        raise ValueError("server boot ID")
    return value


PREFIX = r"^(?:<\d+>)?(?:\[\s*\d+(?:\.\d+)?\]\s*)?"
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
    """The excerpt that goes into the record, the planted crash first."""
    ran = lives(console)
    line = planted_line(ran)
    return [line] + [s for life in ran[1:] for s in life.lines]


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


def random_panic(rig, w, prior, ident):
    """Crash the server while numbered requests run. Returns the look that showed a new start."""
    print("planted crash on the isolated QEMU server", flush=True)
    offset = int(rig.call("console", "--size", timeout=5))
    w.mark("dispatch", dict(event_id=ident, offset=offset, server=int(rig.number)))
    at = clock()
    # The control connection is another one. No unanswered message is sent again and no
    # connection of the witness is replaced.
    with w.traffic() as talk:
        try:
            reply = rig.call("crash", "--restart", "2", timeout=30)
        except RuntimeError:
            # Older drivers wait for a panic banner even after a direct jump.
            fresh = rig.call("console", "--from", str(offset), timeout=10)
            if not re.search(PREFIX + r"sysrq: Trigger a crash", fresh, re.M):
                raise
            planted_line(lives(fresh))
            reply = (f"console_from={offset}\nasked_ns={at}\nboot_before={prior}\n"
                     "planted=sysrq\nclock_source=dispatch\nseen_by=search\n")
        crashed(rig, w, prior, ident, offset, at, w.elapsed(), reply)
        w.enough.set()
        return second_look(rig, w, talk)


def excerpt(rig, w, start):
    lines = crash_lines(rig.call("console", "--from", str(start), timeout=10))
    log = w.path / f"console-{rig.number}.log"
    fresh = log.with_suffix(".new")
    with fresh.open("w") as f:
        f.write("\n".join(lines) + "\n")
        f.flush()
        os.fsync(f.fileno())
    fresh.replace(log)
    return lines[0]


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
    line = excerpt(rig, w, start)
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
    excerpt(rig, w, start)
    second = rig.second()
    if second:
        w.mark("second_linux", dict(**about, **second))
    after = boot(rig)
    if after == prior:
        raise ValueError("kernel did not change")
    w.mark("kernel_changed", dict(**about, before=prior, after=after))


BARRIERS = {"random_panic": random_panic}
