#!/usr/bin/env python3
"""Looks from outside at what `raise grow` did with the dead Linux' memory. It knows only the kernel's own lists and what
`raise old` said before. Runs in the test server; memory.ko has to be there.

  grown.py ram <file>      in the server's first Linux: what is memory there, and of which node. No later one gets
                           anything else, or for another node
  grown.py before <file>   what nobody may get, with a hash of each page; standard input is what `raise old` says
  grown.py after <file> <file of ram>   the same pages again, once all free memory was written over
  grown.py anew <file> <new file>   the same pages as they are now
  grown.py held <file>     only the same pages again, some time later
  grown.py lists           how much memory the server has, and how much of it the next second Linux
"""

import hashlib
import json
import os
import re
import struct
import sys
from collections import Counter, defaultdict
from pathlib import Path

PAGE = 4096
STEP = 1 << 20
BLOCKS = Path("/sys/devices/system/memory")
NODES = Path("/sys/devices/system/node")
OFFLINE, RESERVED = 23, 32
FILLED = b"\xcc" * PAGE


def pages(at, size):
    """Every page of a piece, as it is in memory."""
    with open("/dev/still-memory", "rb", buffering=0) as memory:
        while size:
            step = min(size, STEP)
            piece = os.pread(memory.fileno(), step, at)
            assert len(piece) == step, hex(at)
            yield from (piece[number : number + PAGE] for number in range(0, step, PAGE))
            at, size = at + step, size - step


def flags(at, size):
    """What Linux says of each page of a piece (/proc/kpageflags)."""
    with open("/proc/kpageflags", "rb", buffering=0) as file:
        text = b""
        while len(text) < size // PAGE * 8:
            text += os.pread(file.fileno(), size // PAGE * 8 - len(text), at // PAGE * 8 + len(text))
    return struct.unpack(f"<{size // PAGE}Q", text)


def short(page):
    return hashlib.blake2b(page, digest_size=8).hexdigest()


def blocks():
    size = int((BLOCKS / "block_size_bytes").read_text(), 16)
    return size, {int(path.name[6:]) for path in BLOCKS.glob("memory[0-9]*")}


def nodes():
    """The node of each block of memory."""
    size, _ = blocks()
    return [(int(path.name[6:]) * size, size, int(path.parent.name[4:])) for path in NODES.glob("node[0-9]*/memory[0-9]*")]


def ram(file):
    """The list from which `raise grow` chooses is made anew by each Linux, so what it gives away is held against this one."""
    memory = [(first, last + 1 - first) for first, last in named("System RAM")]
    Path(file).write_text(json.dumps({"memory": memory, "nodes": nodes()}))


def hashes(piece):
    return [short(page) for page in pages(piece["at"], piece["bytes"])]


def before(file):
    held = [
        {"at": int(at, 16), "bytes": int(size), "what": what}
        for at, size, what in re.findall(r"^(0x[0-9a-f]+) (\d+) (.+)$", sys.stdin.read(), re.M)
    ]
    areas = dict(re.findall(r"^(\w+)='?(\w*)'?$", Path("/var/lib/raise/areas").read_text(), re.M))
    for name in "REGION", "KEEP":
        size = int(areas[f"{name}_SIZE"], 0)
        if size:
            held.append({"at": int(areas[f"{name}_AT"], 0), "bytes": size, "what": f"kept {name.lower()}"})
    for piece in held:
        # Whole pages, as Linux gives them out.
        end = -(-(piece["at"] + piece["bytes"]) // PAGE) * PAGE
        piece["at"] = piece["at"] // PAGE * PAGE
        piece["bytes"] = end - piece["at"]
        piece["hashes"] = hashes(piece)
    size, own = blocks()
    Path(file).write_text(json.dumps({"held": held, "own": sorted(own), "memory": memory()}))
    print(f"before: {len(held)} pieces that nobody may get, {memory()} kB")


def named(name):
    """Where the kernel's list of all memory has this name."""
    found = re.findall(rf"^ *([0-9a-f]+)-([0-9a-f]+) : {name}$", Path("/proc/iomem").read_text(), re.M)
    return [(int(first, 16), int(last, 16)) for first, last in found]


def memory():
    return int(re.search(r"^MemTotal: *(\d+)", Path("/proc/meminfo").read_text(), re.M)[1])


def lists():
    """The kernel keeps the place of the next second Linux inside its own memory, or beside it when it came later."""
    ram, places = named("System RAM"), named("Crash kernel")
    beside = [place for place in places if not any(first <= place[0] <= last for first, last in ram)]
    whole, place = (sum(last + 1 - first for first, last in pieces) >> 10 for pieces in (ram + beside, places))
    print(f"lists: memory {whole} kB, place {place} kB")


def look(pieces):
    """What became of the pages that nobody may get, for each kind of them."""
    kinds = defaultdict(Counter)
    ram, places = named("System RAM"), named("Crash kernel")

    def given(at, mark):
        """Whether Linux may hand the page to anybody, or the next second Linux may run in it."""
        mine = any(first <= at <= last for first, last in ram) and not mark >> OFFLINE & 1 and not mark >> RESERVED & 1
        return mine or any(first <= at <= last for first, last in places)

    for piece in pieces:
        kind = kinds[re.sub(r" of [0-9a-f]{4}:.*", "", piece["what"])]
        marks = flags(piece["at"], piece["bytes"])
        look = zip(range(piece["at"], piece["at"] + piece["bytes"], PAGE), marks, piece["hashes"], pages(piece["at"], piece["bytes"]))
        for at, mark, was, page in look:
            kind["pages"] += 1
            kind["changed"] += was != short(page)
            kind["written over"] += page == FILLED
            kind["given"] += given(at, mark)
    return kinds


def tell(kinds):
    for what, kind in kinds.items():
        numbers = ", ".join(f"{name} {kind[name]}" for name in ("pages", "changed", "written over", "given"))
        print(f"held: {what}: {numbers}")


def anew(file, new):
    known = json.loads(Path(file).read_text())
    held = [{**piece, "hashes": hashes(piece)} for piece in known["held"]]
    Path(new).write_text(json.dumps({**known, "held": held}))


def held(file):
    tell(look(json.loads(Path(file).read_text())["held"]))


def after(file, ram):
    known = json.loads(Path(file).read_text())
    server = json.loads(Path(ram).read_text())
    size, now = blocks()
    new = sorted(now - set(known["own"]))
    kinds = look(known["held"])
    # A page that was never memory of this server belongs to somebody else.
    others = kinds["no memory of this server"]
    came = Counter()
    for at in (number * size for number in new):
        was = bytearray(size // PAGE)
        for start, length in server["memory"]:
            first, last = max(start + PAGE - 1, at) // PAGE, min(start + length, at + size) // PAGE
            if last > first:
                was[first - at // PAGE : last - at // PAGE] = b"\1" * (last - first)
        for memory_before, mark, page in zip(was, flags(at, size), pages(at, size)):
            others["pages"] += not memory_before
            others["written over"] += not memory_before and page == FILLED
            others["given"] += not memory_before and not mark >> OFFLINE & 1
            if not mark >> OFFLINE & 1 and not mark >> RESERVED & 1:
                came["pages"] += 1
                came["written over"] += page == FILLED
    tell(kinds)
    print(f"came: {len(new)} blocks of {size >> 20} MiB, pages {came['pages']}, written over {came['written over']}")
    print(f"memory: before {known['memory']} kB, after {memory()} kB")
    # The size of a block is not the same in each Linux of a large server.
    owners = [(node, {was for start, length, was in server["nodes"] if start < at + size and at < start + length}) for at, size, node in nodes()]
    moved = sum(bool(before) and node not in before for node, before in owners)
    print(f"nodes: {len({was for *_, was in server['nodes']})}, blocks of another node than before {moved}")
    lists()


{"ram": ram, "before": before, "after": after, "anew": anew, "held": held, "lists": lists}[sys.argv[1]](*sys.argv[2:])
