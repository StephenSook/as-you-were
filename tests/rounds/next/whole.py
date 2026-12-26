# SPDX-License-Identifier: Apache-2.0
"""Is a server whole again after each of several crashes in a row, without a start in between? tests/rounds/whole.sh asks
each Linux that runs on it, and this puts their answers together. What became of the machines is not asked here: that is
for judge.py and recheck.go.

    whole.py look                       in the server: what this Linux has and says of itself, as JSON
    whole.py judge <folder> <crashes>   the folder has one such answer of each Linux, whatever its file is called
    whole.py judge <folder> <crashes> <program>
                                        the same for answers from before `look` read the worker's program: this is that program,
                                        by the SHA-256 that meta.json beside the folder has of it"""
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

RECORD = Path("/run/raise/grow.json")
BLOCK = Path("/sys/devices/system/memory/block_size_bytes")
MIB = 1 << 20
# What the next second Linux waits in counts as memory that came back. In MiB, at most this may stay away, as in
# still/count.py. It is about the same on every server and so a larger part of a small one: from LARGE on, at least this
# part has to come back too.
LOST = 768
PART = 0.95
LARGE = 10 * 1024
# What may be missing without a name, all together: pages at the edges, which no list of whole blocks can name. In MiB.
EDGES = 8
# What the worker says of the server's memory and what Linux says of it are asked a moment apart.
NEAR = 0.01
# A worker that can say this asks the module for the kept region, and tells what machines can have of it as the server's
# memory. One that cannot tells what Linux has. So the program says which of the two numbers is right.
ASKS = b"the host module is not asked for its kept region"


def said(*command):
    done = subprocess.run(command, capture_output=True, text=True, timeout=20)
    return done.returncode, done.stdout + done.stderr


def tells_region(program):
    return ASKS in Path(program).read_bytes()


def for_machines(line):
    """What the module gives machines of the kept region that the kernel's `line` names, in bytes, and None without one: all but
    its own part in front (virtax_keep_lay_out in virtax/worker/kernel/c/keep.c). That is a page and 12 MiB of tables with 8
    bytes for each page of the region, then 16 MiB for what a crash writes down, then 64 bytes for each page."""
    kept = re.search(r"\bmemmap=(\d+)M\$", line)
    if not kept:
        return None
    size, step = int(kept[1]) * MIB, 2 * MIB
    pages = size // 4096
    return size - sum(-(-part // step) * step for part in (4096 + 12 * MIB + 8 * pages, 16 * MIB, 64 * pages))


def ways():
    """Each drive's queues and how many requests one takes at a time, and the queues in which each card sends."""
    drives = {disk.name: [len(list((disk / "mq").iterdir())), int((disk / "queue/nr_requests").read_text())]
              for disk in Path("/sys/block").iterdir() if (disk / "device").exists() and (disk / "mq").is_dir()}
    cards = {card.name: [len(list(card.glob("queues/tx-*")))]
             for card in Path("/sys/class/net").iterdir() if (card / "device").exists()}
    return drives | cards


def look():
    iomem = Path("/proc/iomem").read_text()
    pieces = {name: [[int(first, 16), int(last, 16) + 1] for first, last in re.findall(rf"^ *(\w+)-(\w+) : {name}$", iomem, re.M)]
              for name in ("System RAM", "Crash kernel")}
    nodes = said("vx", "node", "list", "--json")
    workers = [node for node in json.loads(nodes[1])["members"] if node["kind"] == "worker"] if nodes[0] == 0 else []
    print(json.dumps(dict(
        boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
        line=Path("/proc/cmdline").read_text().strip(),
        memory=pieces["System RAM"],
        place=pieces["Crash kernel"],
        block=int(BLOCK.read_text(), 16),
        total_kb=int(re.search(r"^MemTotal: *(\d+)", Path("/proc/meminfo").read_text(), re.M)[1]),
        processors=len(re.findall(r"^processor\s*:", Path("/proc/cpuinfo").read_text(), re.M)),
        grown=json.loads(RECORD.read_text()) if RECORD.exists() else None,
        loaded=said("/usr/lib/raise/raise", "loaded"),
        worker=dict(cpus=workers[0]["cpus"], memory=workers[0]["memoryTotal"]) if len(workers) == 1 else None,
        tells_region=tells_region(shutil.which("virtax-worker") or "/usr/local/bin/virtax-worker"),
        ways=ways(),
    )))


def without(pieces, others):
    """The parts of `pieces` that are in none of `others`. All are pairs of a begin and an end."""
    left = [tuple(piece) for piece in pieces]
    for begin, end in others:
        left = [part for first, last in left for part in ((first, min(last, begin)), (max(first, end), last)) if part[0] < part[1]]
    return left


def size(pieces):
    return sum(last - first for first, last in pieces)


def every(linux):
    """All memory of a Linux. The place of the next one lies inside its own memory, or beside it when it came later."""
    return linux["memory"] + without(linux["place"], linux["memory"])


def share(first, linux):
    return size(every(linux)) / size(every(first))


def words(linux):
    return dict(re.findall(r"(?:^| )(elfcorehdr|raise\.boot)=(\S+)", linux["line"]))


def row(linuxes):
    """The Linuxes in the order in which they ran: each one names the one that died before it."""
    first = [linux for linux in linuxes if "elfcorehdr" not in words(linux)]
    if len(first) != 1:
        raise ValueError(f"{len(first)} starts of the server, and there has to be one")
    after = {words(linux).get("raise.boot"): linux for linux in linuxes if linux is not first[0]}
    ordered = first
    while ordered[-1]["boot"] in after:
        ordered.append(after.pop(ordered[-1]["boot"]))
    if len(ordered) != len(linuxes):
        raise ValueError(f"{len(linuxes) - len(ordered)} answers are of no Linux in the row")
    return ordered


def wrong(first, linux, sizes):
    """What is not as it has to be in a Linux after a crash, and the MiB that it has not got. `sizes` has the size of a block
    in each Linux of the row: a large server does not have the same in all, and a name is for one of the Linux that gave it."""
    grown, worker = linux["grown"], linux["worker"]
    if not grown:
        return ["it did not take the dead Linux' memory"], None
    missing = without(every(first), every(linux))
    away = size(missing) / MIB
    unnamed = size(without(missing, [(left["at"], left["at"] + sizes.get(left["by"], 0)) for left in grown["left"]])) / MIB
    part = share(first, linux)
    found = list(grown["reasons"])
    if linux["loaded"][0] != 0 or "NOT PROTECTED" in linux["loaded"][1] or not linux["place"]:
        found.append(f"no second Linux waits: {linux['loaded'][1].strip()}")
    if away > LOST:
        found.append(f"more than {LOST} MiB stay away")
    if part < PART and size(every(first)) >= LARGE * MIB:
        found.append(f"it has less than {100 * PART:.0f} % of the memory")
    if unnamed > EDGES:
        found.append(f"{unnamed:.0f} MiB stay away without a name")
    if extra := size(without(linux["memory"], every(first))):
        found.append(f"{extra} bytes are its memory that were none of the first Linux")
    if linux["processors"] < first["processors"] - 1:
        found.append(f"it has {linux['processors']} of {first['processors']} processors")
    region = for_machines(linux["line"]) if linux.get("tells_region") else None
    has = f"the region has {region} bytes for machines" if region else f"Linux has {linux['total_kb']} KiB"
    if not worker or worker["cpus"] != linux["processors"] or (
            worker["memory"] != region if region else abs(worker["memory"] / 1024 / linux["total_kb"] - 1) > NEAR):
        found.append(f"the worker tells of another server: {worker}, and {has}")
    return found, away


def by_program(folder, linuxes, program):
    """The answers with what the worker's `program` tells, when it is the one that ran there."""
    ran = json.loads((folder.parent / "meta.json").read_text())["server"]["programs"]["virtax-worker"]
    if hashlib.sha256(Path(program).read_bytes()).hexdigest() != ran:
        raise ValueError(f"{program} is not the worker's program that ran there")
    if any("tells_region" in linux for linux in linuxes):
        raise ValueError("the answers say themselves what the worker's program tells")
    return [linux | dict(tells_region=tells_region(program)) for linux in linuxes]


def judge(folder, crashes, program=None):
    try:
        linuxes = [json.loads(path.read_text()) for path in sorted(folder.glob("*.json"))]
        if program:
            linuxes = by_program(folder, linuxes, program)
        first, *others = row(linuxes)
        sizes = {linux["boot"]: linux["block"] for linux in linuxes}
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"NOTHING SHOWN: {error}")
        return 1
    bad = 0
    print(f"before: {size(every(first)) / MIB:.0f} MiB with the place of the second Linux, {first['processors']} processors")
    for number, linux in enumerate(others, 1):
        found, away = wrong(first, linux, sizes)
        bad += bool(found)
        names = {}
        for left in (linux["grown"] or {}).get("left", []):
            names[left["why"]] = names.get(left["why"], 0) + left["bytes"] / MIB
        print(f"crash {number}: {'WRONG, ' + '; '.join(found) if found else 'whole again'}; "
              + (f"{away:.0f} MiB less than at the start, {100 * share(first, linux):.1f} % are there, {linux['processors']} processors"
                 if away is not None else "nothing is known")
              + "".join(f"; {mib:.0f} MiB: {why}" for why, mib in names.items())
              # Its driver decided that when this Linux started, and nothing can give it back while it runs.
              + "".join(f"; {name} had {had} and has {linux['ways'].get(name)}"
                        for name, had in sorted(first.get("ways", {}).items()) if linux["ways"].get(name) != had))
    if not others or len(others) != crashes:
        print(f"NOTHING SHOWN: {len(others)} crashes in a row, and there were {crashes}")
        return 1
    print(f"whole again after {crashes - bad} of {crashes} crashes in a row")
    return 1 if bad else 0


if __name__ == "__main__":
    if sys.argv[1:] == ["look"]:
        look()
    elif len(sys.argv) in (4, 5) and sys.argv[1] == "judge":
        sys.exit(judge(Path(sys.argv[2]), int(sys.argv[3]), *sys.argv[4:]))
    else:
        sys.exit(__doc__)
