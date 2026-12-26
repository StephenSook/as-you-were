# Runs in the machines of resize.py, as their only program. It answers on port 8082, one line of JSON for each line of JSON.
# It fills memory with a pattern in which each page names itself, says in which block of the machine's memory each of these
# pages lies, and keeps a process on each processor that counts and writes each number into the next page of a ring. So a page
# that was lost, given twice or put back in another place is found, and so is a processor that lost what it had just written.
import ctypes
import errno
import json
import mmap
import os
import socket
import struct
import threading
import time

PAGE, WORDS, MOST = 4096, 512, (1 << 64) - 1
ODD = 0x9E3779B97F4A7C15
BACK = pow(ODD, -1, 1 << 64)
START = os.urandom(8).hex()  # this start of the program, and what its pattern begins with
SEED = int(START, 16)
libc = ctypes.CDLL(None, use_errno=True)


def text(path):
    with open(path) as file:
        return file.read().strip()


def processors():
    """The processors that are switched on."""
    found = []
    for part in text("/sys/devices/system/cpu/online").split(","):
        low, _, high = part.partition("-")
        found += range(int(low), int(high or low) + 1)
    return found


def blocks():
    """Each block of memory that this Linux has, with its state."""
    root = "/sys/devices/system/memory"
    return {int(name[6:]): text(f"{root}/{name}/state") for name in os.listdir(root) if name[6:].isdigit()}


BOOT, FIRST_PROCESSORS, FIRST_BLOCKS = text("/proc/sys/kernel/random/boot_id"), processors(), set(blocks())
BLOCK = int(text("/sys/devices/system/memory/block_size_bytes"), 16)


def word(page):
    return ((page + 1) * ODD ^ SEED) & MOST


class Area:
    """Memory in which each word names the page that it is in."""

    def __init__(self, mib):
        self.pages = mib << 8
        self.memory = mmap.mmap(-1, mib << 20, flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS)
        # A Linux that was built without huge pages does not know this word, and gives none either.
        no_huge_pages = 15
        if libc.madvise(ctypes.c_void_p(self.at()), ctypes.c_size_t(mib << 20), no_huge_pages) and ctypes.get_errno() != errno.EINVAL:
            raise OSError(ctypes.get_errno(), "madvise")
        for page in range(self.pages):
            self.memory[page * PAGE:(page + 1) * PAGE] = struct.pack("<Q", word(page)) * WORDS

    def at(self):
        return ctypes.addressof(ctypes.c_char.from_buffer(self.memory))

    def check(self):
        """The pages that are wrong, each with what it holds instead."""
        wrong = []
        for page in range(self.pages):
            has = self.memory[page * PAGE:(page + 1) * PAGE]
            if has != struct.pack("<Q", word(page)) * WORDS:
                names = ((struct.unpack_from("<Q", has)[0] ^ SEED) * BACK & MOST) - 1
                wrong.append([page, "zeros" if not any(has) else f"names page {names}" if 0 <= names < self.pages else "something else"])
        return wrong

    def where(self):
        """How many of the pages lie in which block of memory. -1 stands for a page without a place."""
        found = {}
        with open("/proc/self/pagemap", "rb") as file:
            file.seek(self.at() // PAGE * 8)
            for entry, in struct.iter_unpack("<Q", file.read(self.pages * 8)):
                place = entry & ((1 << 55) - 1) if entry >> 63 else 0
                block = place * PAGE // BLOCK if place else -1
                found[block] = found.get(block, 0) + 1
        return found


# A slot for each processor: the count, when that was, the longest pause, the processor it ran on, the number of the check that
# is asked for, the one that was answered, and how many pages of the ring were wrong in it.
SLOT, SLOTS, RING, ASKED = 64, 64, 4096, 32
shared = mmap.mmap(-1, SLOT * SLOTS)
children = {}


def counting(processor):
    at = processor * SLOT
    os.sched_setaffinity(0, {processor})
    ring = mmap.mmap(-1, RING * PAGE, flags=mmap.MAP_PRIVATE | mmap.MAP_ANONYMOUS)
    count, last, longest, answered = 0, time.monotonic_ns(), 0, 0
    while True:
        for count in range(count + 1, count + 1001):
            struct.pack_into("<Q", ring, count % RING * PAGE, count)
        now = time.monotonic_ns()
        longest, last = max(longest, now - last), now
        struct.pack_into("<QQQQ", shared, at, count, now, longest, libc.sched_getcpu())
        asked, = struct.unpack_from("<Q", shared, at + ASKED)
        if asked != answered:
            # Each page of the ring has the last number that went there, or nothing yet.
            wrong = sum(struct.unpack_from("<Q", ring, page * PAGE)[0] != max(count - (count - page) % RING, 0) for page in range(RING))
            answered = asked
            struct.pack_into("<QQ", shared, at + ASKED + 8, answered, wrong)


def count_everywhere():
    for processor in processors():
        if processor not in children:
            child = os.fork()
            if child == 0:
                try:
                    counting(processor)
                finally:
                    os._exit(1)
            children[processor] = child


def slots():
    found = {}
    for processor, child in children.items():
        count, now, longest, on, asked, answered, wrong = struct.unpack_from("<7Q", shared, processor * SLOT)
        found[processor] = {
            "count": count, "ago_ms": (time.monotonic_ns() - now) // 1000000, "longest_gap_ms": longest // 1000000, "on": on,
            "ring": "answered" if asked == answered else "asked", "ring_wrong": wrong, "lives": os.waitpid(child, os.WNOHANG)[0] == 0}
    return found


areas, said = [], {}


def fill(order):
    began = time.monotonic()
    areas.append(Area(order["mib"]))
    said[f"filled {len(areas) - 1}"] = {
        "mib": order["mib"], "pages": areas[-1].pages, "seconds": round(time.monotonic() - began, 2), "blocks": areas[-1].where()}


def check(order):
    number = order["number"]
    for processor in children:
        struct.pack_into("<Q", shared, processor * SLOT + ASKED, number)
    found = {}
    for place, area in enumerate(areas):
        wrong = area.check()
        found[place] = {"pages": area.pages, "wrong": len(wrong), "first": wrong[:9], "blocks": area.where()}
    said[f"checked {number}"] = found


def let_go(_):
    while areas:
        areas.pop().memory.close()
    said["let go"] = True


def in_the_back(what, order):
    def run():
        try:
            what(order)
        except Exception as error:
            said[f"{what.__name__} failed"] = repr(error)
    threading.Thread(target=run, daemon=True).start()


def look():
    now, memory = blocks(), dict(line.split(":") for line in text("/proc/meminfo").splitlines())
    return {
        "boot": BOOT, "up": float(text("/proc/uptime").split()[0]), "processors": processors(), "first_processors": FIRST_PROCESSORS,
        "memory_kib": int(memory["MemTotal"].split()[0]), "free_kib": int(memory["MemFree"].split()[0]), "blocks": len(now),
        "block_mib": BLOCK >> 20, "added": {block: state for block, state in now.items() if block not in FIRST_BLOCKS},
        "slots": slots(), "said": dict(said)}


def serve(connection, number):
    asked = 0
    with connection, connection.makefile("rwb", buffering=0) as lines:
        for line in lines:
            asked, order = asked + 1, json.loads(line)
            counts = {processor: struct.unpack_from("<Q", shared, processor * SLOT)[0] for processor in list(children)}
            answer = {"n": order["n"], "connection": number, "asked": asked, "start": START, "counts": counts}
            try:
                match order["do"]:
                    case "look":
                        answer.update(look())
                    case "count":
                        count_everywhere()
                    case "fill":
                        in_the_back(fill, order)
                    case "check":
                        in_the_back(check, order)
                    case "let go":
                        in_the_back(let_go, order)
                    case "spoil":  # The next check has to name page 7.
                        areas[0].memory[7 * PAGE + 100] ^= 1
            except Exception as error:
                answer["error"] = repr(error)
            connection.sendall(json.dumps(answer).encode() + b"\n")


door = socket.create_server(("0.0.0.0", 8082))
for number in range(1, 1 << 30):
    connection, _ = door.accept()
    connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    threading.Thread(target=serve, args=(connection, number), daemon=True).start()
