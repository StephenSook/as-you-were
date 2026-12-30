#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""A copy of a round in which the machine's clock jumps. planted-steps.py <folder of a round> <new folder> <line> <seconds> [<line of the asks>]

From the spoken line <line> on, the machine's own clock in listens.txt and in the machine's record numbers.txt.gz is <seconds> later than it
was. With a fifth argument the same is done to the answers from that number on, as when the whole machine's clock jumps. All else is copied
and unpacked, so that the third counter can read it. The packets keep their old lengths. When a time gets one digit more, the counter
says that too ("byte totals differ")."""
import gzip
import lzma
from pathlib import Path
import sys


def moved(text, first, seconds, number, clock, mine):
    out = []
    for line in text.splitlines(True):
        words = line.split()
        if mine(words) and int(words[number]) >= first:
            line = line.replace(f" {words[clock]} ", f" {float(words[clock]) + seconds:.3f} ", 1)
        out.append(line)
    return "".join(out)


def main(source, target, spoken, seconds, answers=None):
    target.mkdir(parents=True)
    for path in source.rglob("*"):
        if path.is_file():
            to = target / path.relative_to(source)
            to.parent.mkdir(parents=True, exist_ok=True)
            data = path.read_bytes()
            to.with_name(to.name.removesuffix(".xz")).write_bytes(lzma.decompress(data) if path.suffix == ".xz" else data)
    before = after = gzip.decompress((target / "numbers.txt.gz").read_bytes()).decode()
    for name, first, record in (("listens.txt", spoken, lambda w: w[0] == "say"), ("asks.txt", answers, lambda w: w[0].isdigit())):
        if first is None:
            continue
        text = (target / name).read_text(encoding="utf-8")
        changed = moved(text, first, seconds, 2, 7, lambda w: len(w) > 8)
        if changed == text:
            sys.exit(f"{name} has no line {first}: nothing was planted")
        (target / name).write_bytes(changed.encode())
        after = moved(after, first, seconds, 1 if name == "listens.txt" else 0, 5 if name == "listens.txt" else 4, record)
    if after == before:
        sys.exit("the machine's record was not changed")
    (target / "numbers.txt.gz").write_bytes(gzip.compress(after.encode()))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), float(sys.argv[4]), int(sys.argv[5]) if len(sys.argv) > 5 else None)
