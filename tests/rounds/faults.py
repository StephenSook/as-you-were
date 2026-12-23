"""Seeded external faults. A marker from an earlier boot cannot count."""
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import os
import json
from pathlib import Path
import random
import re

if __package__:
    from .witness import BOOT, clock, unique_fields
else:
    from witness import BOOT, clock, unique_fields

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


def random_panic(rig, w, prior, ident):
    print("planted crash on the isolated QEMU server", flush=True)
    offset = int(rig.call("console", "--size", timeout=5))
    w.mark("dispatch", dict(event_id=ident, offset=offset, server=int(rig.number)))
    at = clock()
    # Keep requests in flight while the separate control connection dispatches.
    # Do not retry an unanswered message or replace the TCP connection.
    with ThreadPoolExecutor(max_workers=1) as pool:
        dispatch = pool.submit(rig.call, "crash", "--restart", "2", timeout=30)
        for _ in range(64):
            if dispatch.done():
                break
            try:
                w.exchange("work" if w.first == "caller" else "pulse")
                if w.first == "guest":
                    w.exchange("arm")
            except (ConnectionError, TimeoutError) as exc:
                w.mark("traffic_stopped", {"reason": type(exc).__name__})
                break
        reply = dispatch.result()
    fields = dict(s.split("=", 1) for s in reply.splitlines() if "=" in s)
    start = int(fields["console_from"])
    asked = int(fields["asked_ns"])
    if (start < offset or fields["boot_before"] != prior or fields["planted"] != "sysrq"
            or not at <= asked <= clock()):
        raise ValueError("unmatched dispatch")
    console = rig.call("console", "--from", str(start), timeout=10).replace("\r", "")
    lines = [line for line in console.splitlines() if "Kernel panic" in line]
    if (len(lines) != 1 or fields["panic"] != lines[0] or
            not re.fullmatch(r"[\[\] 0-9.]*Kernel panic - not syncing: sysrq triggered crash", lines[0])):
        raise ValueError("missing fresh panic")
    log = f"console-{rig.number}.log"
    with (w.path / log).open("x") as f:
        f.write(lines[0] + "\n")
        f.flush()
        os.fsync(f.fileno())
    w.mark("panic", dict(server=int(rig.number), event_id=ident, console_from=start,
           asked_ns=asked, offset_ms=(asked - w.start) // 1_000_000, hits=len(lines),
           line=lines[0], console=log, planted="sysrq"))
    rig.call("wait", timeout=120)
    after = boot(rig)
    if after == prior:
        raise ValueError("kernel did not change")
    w.mark("kernel_changed", dict(server=int(rig.number), event_id=ident,
                                   before=prior, after=after))


BARRIERS = {"random_panic": random_panic}
