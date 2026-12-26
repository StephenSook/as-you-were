#!/usr/bin/env python3
"""Looks from outside at what `raise grow` did with the dead Linux' memory. It knows only the kernel's own lists and what
`raise old` said before. Runs in the test server; memory.ko has to be there.

  grown.py ram <file>      in the server's first Linux: what is memory there, and of which node. No later one gets
                           anything else, or for another node
  grown.py before <file>   what nobody may get, with a hash of each page; standard input is what `raise old` says
  grown.py after <file> <file of ram>   the same pages again, once all free memory was written over
  grown.py anew <file> <new file>   the same pages as they are now, and who wrote those that are not as they were in <file>:
                           the stand-in for a machine that region.c made since then, this Linux, or UNKNOWN
  grown.py held <file>     only the same pages again, some time later
  grown.py mark <file>     fills the page that the next Linux writes over at its start. Nobody else has it
  grown.py marked <file>   what of that page is not as the Linux before filled it
  grown.py lists           how much memory the server has, and how much of it the next second Linux
"""

import base64
import hashlib
import json
import os
import re
import struct
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

PAGE = 4096
STEP = 1 << 20
BLOCKS = Path("/sys/devices/system/memory")
NODES = Path("/sys/devices/system/node")
OFFLINE, RESERVED = 23, 32
FILLED = b"\xcc" * PAGE
MEMORY = "/dev/still-memory"
MARK = Path("/sys/module/memory/parameters/mark")
# As `raise old` calls it, on a server with UEFI.
WRITES = "what the next Linux writes over"
# As virtax/worker/kernel/c/keep.h has it: the head of the kept region, a layer's two slots, a region's two, and a note.
HEAD = struct.Struct("<QII11Q2I")
MAGIC, VERSION = 0x3150454B58545256, 4
LAYER, LAYERS = 2 * 1024, 4096
REGION, REGIONS = 2 * 512, 1024
DEPTH, CHAIN = 160, 168
INDEX = 40
# region.c fills it with other bytes in each Linux: the first word of this is where they begin.
BOOT = Path("/proc/sys/kernel/random/boot_id")


def pages(at, size):
    """Every page of a piece, as it is in memory."""
    with open(MEMORY, "rb", buffering=0) as memory:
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


def kind(piece):
    """A page table is one of many: for which card it is says nothing here."""
    return re.sub(r" of [0-9a-f]{4}:.*", "", piece["what"])


def seen(piece):
    """What is kept of a piece: a hash of each page, and of the table that says what a card may do also the bytes."""
    text = {"hashes": [short(page) for page in pages(piece["at"], piece["bytes"])]}
    if piece["what"] == "table of devices":
        text["raw"] = base64.b64encode(some(piece["at"], piece["bytes"])).decode()
    return text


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
        piece |= seen(piece)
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


def look(when, pieces):
    """What became of the pages that nobody may get, for each kind of them."""
    kinds = defaultdict(Counter)
    ram, places = named("System RAM"), named("Crash kernel")

    def given(at, mark):
        """Whether Linux may hand the page to anybody, or the next second Linux may run in it."""
        mine = any(first <= at <= last for first, last in ram) and not mark >> OFFLINE & 1 and not mark >> RESERVED & 1
        return mine or any(first <= at <= last for first, last in places)

    for piece in pieces:
        count = kinds[kind(piece)]
        changed = []
        marks = flags(piece["at"], piece["bytes"])
        look = zip(range(piece["at"], piece["at"] + piece["bytes"], PAGE), marks, piece["hashes"], pages(piece["at"], piece["bytes"]))
        for at, mark, was, page in look:
            count["pages"] += 1
            if was != short(page):
                count["changed"] += 1
                changed.append(at)
                # Linux fills the memory of its own start with the same byte, and a restart leaves that there.
                count["written over"] += page == FILLED
            count["given"] += given(at, mark)
        wrote(when, piece, changed)
    return kinds


def filled(page):
    """What plant.h puts into this page of the stand-in."""
    words, seed = [], int(BOOT.read_text().split("-")[0], 16)
    for word in range(PAGE // 8):
        x = seed + (page * 512 + word) * 0x9E3779B97F4A7C15 & (1 << 64) - 1
        x = (x ^ x >> 30) * 0xBF58476D1CE4E5B9 & (1 << 64) - 1
        words.append(x ^ x >> 27)
    return struct.pack("<512Q", *words)


def some(at, size):
    first, last = at // PAGE * PAGE, -(-(at + size) // PAGE) * PAGE
    return b"".join(pages(first, last - first))[at - first :][:size]


def in_region(start, changed, _):
    """The stand-in for a machine that this test makes, by its own bytes, and what the module writes into its lists for it."""
    head = HEAD.unpack(some(start, HEAD.size))
    magic, version, _, at, _, tables, _, notes, _, room, _, structs, _, given, _, page_struct = head
    assert (magic, version, at) == (MAGIC, VERSION, start), "this is not the kept region that is known here"
    own, lists, layers = set(), set(), set()
    for page in changed:
        if page < start + given:
            continue
        number = (page - start) // PAGE
        note, = struct.unpack("<Q", some(start + notes + number * 8, 8))
        if note and some(page, PAGE) == filled(note & (1 << INDEX) - 1):
            own.add(page)
            layers.add(note >> INDEX)
            lists |= {(start + notes + number * 8) // PAGE * PAGE, (start + structs + number * page_struct) // PAGE * PAGE}
    lists |= {(start + tables + layer * LAYER) // PAGE * PAGE for layer in layers}
    table = start + tables + LAYERS * LAYER
    text = some(table, REGIONS * REGION)
    for slot in range(0, len(text), REGION // 2):
        depth, = struct.unpack_from("<I", text, slot + DEPTH)
        if 0 < depth <= 64 and struct.unpack_from("<I", text, slot + CHAIN + 4 * (depth - 1))[0] in layers:
            lists.add((table + slot) // PAGE * PAGE)
    parts = sorted([(0, "head"), (tables, "tables"), (notes, "notes"), (room, "room"), (structs, "structs"), (given, "pages")])
    for page in changed:
        yield page, ("the stand-in of this test" if page in own else "the module's lists about that stand-in" if page in lists else
                     f"UNKNOWN, in its {[name for begin, name in parts if start + begin <= page][-1]}")


def in_ring(_, changed, __):
    """AMD's commands have 16 bytes, and their kind in the upper four bits of the second word. 0 is a place not used yet."""
    for page in changed:
        kinds = {word >> 28 for word in struct.unpack("<1024I", some(page, PAGE))[1::4]}
        yield page, "commands of this Linux to its IOMMU" if kinds <= set(range(9)) and kinds != {0} else "UNKNOWN, no commands"


def card(number):
    return Path("/sys/bus/pci/devices") / f"0000:{number >> 8:02x}:{number >> 3 & 31:02x}.{number & 7}"


def in_table(start, changed, was):
    """An entry of 32 bytes for each card. This Linux writes those of cards that it has a driver for."""
    for page in changed:
        now, cards = some(page, PAGE), []
        for at in range(0, PAGE, 32):
            if now[at : at + 32] != was[page - start + at :][:32]:
                cards.append(card((page - start + at) // 32))
        drivers = [(one / "driver").resolve().name if (one / "driver").exists() else None for one in cards]
        for one, driver in zip(cards, drivers):
            print(f"entry: {one.name}, {driver or 'no driver'}")
        yield page, ("the entry of a card that this Linux has a driver for" if cards and all(drivers) else
                     f"UNKNOWN, the entry of {' '.join(one.name for one in cards) or 'no card'}")


def in_keep(start, changed, _):
    """Its file system says which block is whose."""
    drive = subprocess.run(["findmnt", "-n", "-o", "SOURCE", "/keep"], check=True, capture_output=True, text=True).stdout.strip()

    def ask(what):
        return subprocess.run(["debugfs", "-R", what, drive], check=True, capture_output=True, text=True).stdout

    size = int(re.search(r"^Block size: +(\d+)$", ask("stats -h"), re.M)[1])
    for page in changed:
        first = (page - start) // size
        blocks = range(first, max((page - start + PAGE) // size, first + 1))
        said = [line.split("\t") for line in ask("icheck " + " ".join(map(str, blocks))).splitlines()[1:]]
        nodes = {node for _, node in said if node.isdigit()}
        used = any("marked in use" in ask(f"testb {block}") for block in blocks)
        if page == start:
            yield page, "the first block of the file system of /keep"
        elif nodes == {"8"}:
            yield page, "the journal of the file system of /keep"
        elif nodes:
            yield page, "a file in /keep"
        else:
            yield page, "the lists of the file system of /keep" if used else "UNKNOWN, a block that no file has"


NAMED = {"kept region": in_region, "ring of commands": in_ring, "table of devices": in_table, "kept keep": in_keep}


def wrote(when, piece, changed):
    """Says who wrote the pages of a piece that are not as they were, and where one lies that nothing here explains."""
    was = base64.b64decode(piece.get("raw", ""))
    said = list(NAMED[piece["what"]](piece["at"], changed, was)) if piece["what"] in NAMED else [(page, "UNKNOWN") for page in changed]
    for who, count in Counter(who for _, who in said).items():
        print(f"wrote: {when}: {kind(piece)}: {count} pages, {who}")
    for page, who in [one for one in said if one[1].startswith("UNKNOWN")][:16]:
        print(f"wrote: at {page - piece['at']:#x} of it: {some(page, 64).hex()}")


def tell(kinds):
    for what, kind in kinds.items():
        numbers = ", ".join(f"{name} {kind[name]}" for name in ("pages", "changed", "written over", "given"))
        print(f"held: {what}: {numbers}")


def anew(file, new):
    known = json.loads(Path(file).read_text())
    held = [{**piece, **seen(piece)} for piece in known["held"]]
    Path(new).write_text(json.dumps({**known, "held": held}))
    for piece, now in zip(known["held"], held):
        changed = [piece["at"] + number * PAGE for number, pair in enumerate(zip(piece["hashes"], now["hashes"])) if len(set(pair)) > 1]
        print(f"since: {kind(piece)}: pages {len(piece['hashes'])}, changed {len(changed)}")
        wrote("since", piece, changed)


def mark(file):
    known = json.loads(Path(file).read_text())
    for piece in known["held"]:
        if piece["what"] == WRITES:
            for at in range(piece["at"], piece["at"] + piece["bytes"], PAGE):
                MARK.write_text(hex(at))
            piece |= seen(piece)
            print(f"marked: {piece['hashes'].count(short(FILLED))} pages for the next Linux to write over")
    Path(file).write_text(json.dumps(known))


def marked(file):
    for piece in json.loads(Path(file).read_text())["held"]:
        if piece["what"] == WRITES:
            text = b"".join(pages(piece["at"], piece["bytes"]))
            gone = [(at, byte) for at, byte in enumerate(text) if byte != FILLED[0]]
            what = f", from {gone[0][0]:#x} on, {'not ' if any(byte for _, byte in gone) else ''}all zeros" if gone else ""
            print(f"written: {len(gone)} bytes of that page{what}")


def held(file):
    tell(look("under load", json.loads(Path(file).read_text())["held"]))


def after(file, ram):
    known = json.loads(Path(file).read_text())
    server = json.loads(Path(ram).read_text())
    size, now = blocks()
    new = sorted(now - set(known["own"]))
    kinds = look("raise grow", known["held"])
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


if __name__ == "__main__":
    {"ram": ram, "before": before, "after": after, "anew": anew, "held": held, "mark": mark, "marked": marked, "lists": lists}[sys.argv[1]](*sys.argv[2:])
