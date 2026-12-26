# SPDX-License-Identifier: Apache-2.0
"""Runs on a server as root: in which pages of the server the memory of its machines lies, as the page tables of the
programs that run them say it.

  pages.py find <monitor> <text of 32 characters>   the one page of this machine that is full of the text, by its number
  pages.py who <page> <pages on each side>          which monitors have it and those beside it, and how many pages all have
"""
from array import array
import json
from pathlib import Path
import sys

PAGE = 4096
PRESENT, NUMBER = 1 << 63, (1 << 55) - 1


def machines(proc):
    """The programs that run a machine now, by the processors of one that they hold."""
    for of in sorted((d for d in proc.iterdir() if d.name.isdecimal()), key=lambda d: int(d.name)):
        try:
            if (of / "comm").read_text().strip() == "virtax-vmm" and any("kvm-vcpu" in str(fd.readlink()) for fd in (of / "fd").iterdir()):
                yield of
        except OSError:
            continue  # It ended while it was looked at.


def pages(of):
    """Where the program has a page of its machine's memory, and which one. Only root is told the second."""
    with (of / "pagemap").open("rb", buffering=0) as table:
        for line in (of / "maps").read_text().splitlines():
            if not line.endswith("/virtax-memory"):
                continue
            first, end = (int(at, 16) // PAGE for at in line.split()[0].split("-"))
            entries = array("Q")
            table.seek(first * 8)
            while len(entries) < end - first and (some := table.read(min(1 << 20, (end - first - len(entries)) * 8))):
                entries.frombytes(some)
            for at, entry in enumerate(entries, first):
                if entry & PRESENT:
                    if not entry & NUMBER:
                        raise PermissionError("the kernel does not say which page it is")
                    yield at, entry & NUMBER


def find(of, text):
    whole = text.encode() * (PAGE // len(text))
    with (of / "mem").open("rb", buffering=0) as memory:
        found = set()
        for at, page in pages(of):
            memory.seek(at * PAGE)
            if memory.read(PAGE) == whole:
                found.add(page)
    return found.pop() if len(found) == 1 else None


def who(proc, page, beside):
    has, all_pages = {near: [] for near in range(page - beside, page + beside + 1)}, set()
    for of in machines(proc):
        its = {number for _, number in pages(of)}
        all_pages |= its
        for near in has.keys() & its:
            has[near].append(int(of.name))
    return dict(has=has.pop(page), beside=[bool(of) for of in has.values()], pages=len(all_pages))


if __name__ == "__main__":
    what, *words = sys.argv[1:]
    proc = Path("/proc")
    print(json.dumps(find(proc / words[0], words[1]) if what == "find" else who(proc, *map(int, words))))
