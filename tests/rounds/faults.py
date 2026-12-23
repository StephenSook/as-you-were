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


def schedule(cases, seeds, rounds):
    if sorted(item["name"] for item in cases["cases"]) != ["live", "panic", "restart"]:
        raise ValueError("incomplete or duplicate control coverage")
    if not 0 < rounds <= len(seeds):
        raise ValueError("rounds exceed seed list")
    for i, seed in enumerate(seeds[:rounds]):
        rng = random.Random(seed)
        ordered = cases["cases"].copy()
        rng.shuffle(ordered)
        for item in ordered:
            yield dict(case=item["name"], expected=item["expected"], reason=item["reason"],
                       seed=seed, first=("caller", "guest")[i % 2],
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
START = re.compile(PREFIX + r"Linux version \S+")
CMD = re.compile(PREFIX + r"Kernel command line: ")
CORE = re.compile(r"(?:^|\s)(elfcorehdr=(?:(?:0x)?[0-9a-fA-F]+[KMG]?@)?"
                  r"(?:0x)?0*[1-9a-fA-F][0-9a-fA-F]*[KMG]?)(?=\s|$)")


def crash_lines(console):
    """Return a minimal excerpt from bytes after the dispatch offset only."""
    lines = console.replace("\r", "").splitlines()
    panics = [s for s in lines if re.match(PREFIX + "Kernel panic", s)]
    if panics:
        if len(panics) == 1 and PANIC.fullmatch(panics[0]):
            return panics
        raise ValueError("unexpected panic")
    faults = [i for i, s in enumerate(lines) if DIRECT.match(s)]
    starts = [i for i, s in enumerate(lines) if START.match(s)]
    if not faults or len(starts) != 1 or starts[0] <= faults[-1]:
        raise ValueError("missing second kernel start")
    commands = [s for s in lines[starts[0]+1:] if CMD.match(s)]
    if len(commands) != 1 or len(tokens := CORE.findall(commands[0])) != 1:
        raise ValueError("missing crash record")
    # The remaining kernel arguments can include private endpoints.
    return [DIRECT.match(lines[faults[0]])[0], START.match(lines[starts[0]])[0],
            CMD.match(commands[0])[0] + tokens[0]]


def crash_matches(console, marker):
    hits = crash_lines(console)
    return console.splitlines()[0] == marker and (hits[0] == marker or
            (len(hits) == 3 and marker.startswith(hits[0])))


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
            if len(crash_lines(fresh)) != 3:
                raise
            reply = (f"console_from={offset}\nasked_ns={at}\nboot_before={prior}\n"
                     "planted=sysrq\nclock_source=dispatch\n")
        w.enough.set()
        crashed(rig, w, prior, ident, offset, at, reply)
        return second_look(rig, w, talk)


def crashed(rig, w, prior, ident, offset, at, reply):
    fields = dict(s.split("=", 1) for s in reply.splitlines() if "=" in s)
    start = int(fields["console_from"])
    asked = int(fields["asked_ns"])
    if (start < offset or fields["boot_before"] != prior or fields["planted"] != "sysrq"
            or not at <= asked <= clock()):
        raise ValueError("unmatched dispatch")
    console = rig.call("console", "--from", str(start), timeout=10).replace("\r", "")
    if not any(PANIC.fullmatch(s) for s in console.splitlines()):
        rig.call("wait", timeout=120)
        console = rig.call("console", "--from", str(start), timeout=10)
    lines = crash_lines(console)
    if len(lines) == 1 and fields.get("panic") != lines[0]:
        raise ValueError("missing fresh panic")
    log = f"console-{rig.number}.log"
    with (w.path / log).open("x") as f:
        f.write("\n".join(lines) + "\n")
        f.flush()
        os.fsync(f.fileno())
    w.mark("panic", dict(server=int(rig.number), event_id=ident, console_from=start,
           asked_ns=asked, offset_ms=(asked - w.start) // 1_000_000, hits=1,
           clock_source=fields.get("clock_source", "server driver"),
           line=lines[0], console=log, planted="sysrq"))
    if len(lines) == 1:
        rig.call("wait", timeout=120)
    else:
        w.mark("second_linux", dict(server=int(rig.number), event_id=ident,
                                    line=lines[2], console=log))
    after = boot(rig)
    if after == prior:
        raise ValueError("kernel did not change")
    w.mark("kernel_changed", dict(server=int(rig.number), event_id=ident,
                                   before=prior, after=after))


BARRIERS = {"random_panic": random_panic}
