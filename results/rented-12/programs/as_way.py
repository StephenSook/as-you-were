#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""A program of tests/hundred that looks for the line of a panic, made to look for the first line of another death.

  as_way.py <way> panics|count <the words of that program>

An Oops and a BUG go into the second Linux at the end of their own text, and the line "Kernel panic - not syncing" never comes. So for
these two ways the moment of the crash is their first line. In the text of the program its one pattern is replaced by the one of the way,
and nothing else. For the ways that end with that line, nothing is replaced."""
from pathlib import Path
import sys

USUAL = "Kernel panic - not syncing"
FIRST = dict(oops="BUG: kernel NULL pointer dereference", irq="kernel BUG at ", vcpu=USUAL, lockup=USUAL, write=USUAL)
PATTERN = dict(panics='WORDS, NOT = b"{}", b"end Kernel panic"', count='r"(?<!end ){}"')


def changed(way, which, text):
    old, new = (PATTERN[which].format(words) for words in (USUAL, FIRST[way]))
    if text.count(old) != 1:
        raise SystemExit(f"{which}.py does not have its pattern once")
    return text.replace(old, new)


if __name__ == "__main__":
    way, which, *words = sys.argv[1:]
    path = Path("tests/hundred", f"{which}.py").resolve()
    sys.argv = [str(path), *words]
    sys.path.insert(0, str(path.parent))
    exec(compile(changed(way, which, path.read_text()), str(path), "exec"), dict(__name__="__main__", __file__=str(path)))
