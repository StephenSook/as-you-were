#!/usr/bin/env python3
"""The two drives of a RAID1 as files of this computer: are they equal, where the file system lies?

legs.py differ <a> <b>     how many blocks of 4 KiB differ
legs.py plant <a> <b>      changes b in one block of what was being written at the crash, as a write that reached only a
"""
import mmap
import sys

PART, RECORD, BLOCK = 9 << 20, 4096, 4096
BUSY = b"y\n" * (BLOCK // 2)


def area(leg):
    """From where to where the content lies, as md's record on the drive says."""
    head = leg[PART + RECORD : PART + RECORD + 256]
    if head[:4] != bytes.fromhex("fc4e2ba9"):
        sys.exit("no record of md at the place where these drives have it")
    start, sectors = (int.from_bytes(head[at : at + 8], "little") for at in (128, 80))
    return PART + start * 512, PART + (start + sectors) * 512


def main(what, one, two):
    with open(one, "rb") as a, open(two, "r+b") as b:
        first = mmap.mmap(a.fileno(), 0, access=mmap.ACCESS_READ)
        second = mmap.mmap(b.fileno(), 0)
        start, end = area(first)
        if (start, end) != area(second):
            sys.exit("the two drives have their content at different places")
        if what == "differ":
            print(sum(first[at : at + BLOCK] != second[at : at + BLOCK] for at in range(start, end, BLOCK)))
            return
        at = next((at for at in range(start, end, BLOCK) if first[at : at + BLOCK] == BUSY), None)
        if at is None:
            sys.exit("nothing of what was being written is on the drive")
        second[at : at + BLOCK] = b"\xa5" * BLOCK


if __name__ == "__main__":
    if len(sys.argv) != 4 or sys.argv[1] not in ("differ", "plant"):
        sys.exit(__doc__)
    main(*sys.argv[1:])
