#!/usr/bin/env python3
"""Tries /dev/virtax-next with everything that it has to refuse. Runs in the test server, before `raise grow`.

  door.py absent         in a Linux that did not wake after a crash: there is no such device, also with the module loaded
  door.py refuses        in the second one: only root with the right to administer gets through, and nothing wrong is taken
  door.py ask            asks once, for `refuses`, as whoever runs it
"""

import ctypes
import fcntl
import os
import re
import stat
import subprocess
import sys
from pathlib import Path

DOOR = "/dev/virtax-next"
GIVE = 0xC0B07860
PAGE = 4096
BLOCKS = Path("/sys/devices/system/memory")


class Hole(ctypes.Structure):
    _fields_ = [("at", ctypes.c_uint64), ("size", ctypes.c_uint64)]


class Give(ctypes.Structure):
    _fields_ = [
        ("at", ctypes.c_uint64),
        ("size", ctypes.c_uint64),
        ("holes", ctypes.c_uint64),
        ("count", ctypes.c_uint32),
        ("use", ctypes.c_uint32),
        ("resource", ctypes.c_uint64),
        ("given", ctypes.c_uint64),
        ("refused", ctypes.c_char * 128),
    ]


def ask(at=0, size=0, holes=(), use=0, resource=0):
    """What the module answers: the error's name and its words."""
    list = (Hole * max(len(holes), 1))(*holes)
    give = Give(at, size, ctypes.addressof(list) if holes else 0, len(holes), use, resource)
    try:
        door = os.open(DOOR, os.O_RDWR)
    except OSError as error:
        return f"open {error.strerror}"
    try:
        fcntl.ioctl(door, GIVE, give)
    except OSError as error:
        return f"{error.strerror}: {give.refused.decode()}"
    finally:
        os.close(door)
    return f"TAKEN {give.given}"


def absent():
    loaded = Path("/sys/module/virtax_host").exists()
    print(f"door: module loaded {loaded}, device {'THERE' if os.path.exists(DOOR) else 'not there'}")


def symbol(name):
    return int(re.search(rf"^(\w+) \w {name}$", Path("/proc/kallsyms").read_text(), re.M)[1], 16)


def refuses():
    failed = 0

    def check(what, wanted, got):
        nonlocal failed
        failed += wanted != got
        print(f"door: {'ok' if wanted == got else 'WRONG'}: {what}: {got}" + ("" if wanted == got else f", wanted: {wanted}"))

    def as_other(*words):
        # Somebody else cannot read this file where it lies.
        me = Path(__file__).read_text()
        run = subprocess.run([*words, sys.executable, "-I", "-", "ask"], input=me, capture_output=True, text=True)
        return (run.stdout + run.stderr).strip()

    about = os.stat(DOOR)
    check("owner, group and mode", "0 0 600", f"{about.st_uid} {about.st_gid} {stat.S_IMODE(about.st_mode):o}")
    check("somebody else", "open Permission denied", as_other("setpriv", "--reuid=65534", "--regid=65534", "--clear-groups"))
    check(
        "root without the right to administer",
        "Operation not permitted:",
        as_other("setpriv", "--bounding-set=-sys_admin", "--inh-caps=-sys_admin"),
    )
    size = int((BLOCKS / "block_size_bytes").read_text(), 16)
    own = {int(path.name[6:]) for path in BLOCKS.glob("memory[0-9]*")}
    areas = dict(re.findall(r"^(\w+)='?(\w*)'?$", Path("/var/lib/raise/areas").read_text(), re.M))
    region, keep = (int(areas[name], 0) for name in ("REGION_AT", "KEEP_AT"))
    # The block behind all that is used, which there is not: no wrong try can do harm there.
    free = 1 << 40
    known = "Invalid argument: something that the kernel knows lies in the piece (/proc/iomem)"
    blocks = "Invalid argument: the piece is not in whole blocks of memory"
    order = "Invalid argument: the holes are not in order, or not in the piece"
    place = "Invalid argument: this is not where the kernel looks for the place of a second Linux"
    check("nothing", blocks, ask())
    check("half a block", blocks, ask(free, size // 2))
    check("a block that begins in the middle", blocks, ask(free + size // 2, size))
    check("more than there are addresses", blocks, ask((1 << 64) - size, 2 * size))
    check("the kept region", known, ask(region, size))
    check("the kept disk", known, ask(keep, size))
    check("the end of the kept region and what comes after it", known, ask(region + int(areas["REGION_SIZE"], 0) - size, 2 * size))
    check("this Linux' own memory", known, ask(max(own) * size, size))
    check("something else than there is", "Invalid argument: it does not say what the piece is for", ask(free, size, use=3))
    check("half a page as a hole", "Invalid argument: a hole is not in whole pages", ask(free, size, [(free, PAGE // 2)]))
    check("a hole before the piece", order, ask(free, size, [(free - PAGE, PAGE)]))
    check("a hole over its end", order, ask(free, size, [(free + size - PAGE, 2 * PAGE)]))
    check("a hole that goes round", order, ask(free, size, [(free + PAGE, (1 << 64) - PAGE)]))
    check("two holes on each other", order, ask(free, size, [(free, 2 * PAGE), (free + PAGE, PAGE)]))
    check("a place with a hole", "Invalid argument: a place for a second Linux has no holes", ask(free, size, [(free, PAGE)], use=1))
    low = "Invalid argument: the low part is not in whole steps of 16 MiB"
    check("a low part that begins a page later", low, ask(free + PAGE, 1 << 28, use=2))
    check("a low part without its last page", low, ask(free, (1 << 28) - PAGE, use=2))
    check("a low part where this Linux has no memory at all", "Invalid argument: the low part ends above all memory that this Linux has",
          ask(free, 1 << 28, use=2))
    check("a low part in the kept region", known, ask(-(-region >> 24) << 24, 1 << 24, use=2))
    check("a low part with a hole", "Invalid argument: a place for a second Linux has no holes", ask(1 << 24, 1 << 24, [(1 << 24, PAGE)], use=2))
    check("a low part and no address", place, ask(1 << 24, 1 << 24, use=2))
    check("no address", place, ask(free, size, use=1))
    check("an address that is none", place, ask(free, size, use=1, resource=0xDEAD << 48))
    check("another thing of the kernel", place, ask(free, size, use=1, resource=symbol("iomem_resource")))
    print(f"door: {failed} wrong")
    return failed


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["absent"]:
            absent()
        case ["ask"]:
            print(ask())
        case ["refuses"]:
            sys.exit(refuses() != 0)
