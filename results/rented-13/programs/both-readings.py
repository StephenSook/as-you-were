#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The last line of the third counter before its repair and after it, for every round of a folder of results.

  both-readings.py <the counter before> <a folder with rounds> ...

The counter before is tests/hundred-count/count.py of the branch wip/hundred-third-count. A round is each folder that has listens.txt or
listens.txt.xz. Packed files are unpacked into a folder that goes away again."""
import gzip
import lzma
from pathlib import Path
import re
import subprocess
import sys
import tempfile

AFTER = Path(__file__).resolve().parent / "third-repaired.py"


def last(program, folder):
    said = subprocess.run([sys.executable, "-I", "-B", program, folder], capture_output=True, text=True).stdout.strip().splitlines()
    return said[-1] if said else "no word"


def readings(before, one):
    with tempfile.TemporaryDirectory() as room:
        for path in one.iterdir():
            if path.is_file():
                data = path.read_bytes()
                data, name = (lzma.decompress(data), path.stem) if path.suffix == ".xz" else (data, path.name)
                # Both counters want the numbers packed by gzip, and one page has them packed anew.
                data, name = (gzip.compress(data), "numbers.txt.gz") if name == "numbers.txt" else (data, name)
                (Path(room) / name).write_bytes(data)
        return last(before, room), last(AFTER, room)


def main(before, folders):
    same = other = 0
    for folder in folders:
        rounds = {p.parent for name in ("listens.txt", "listens.txt.xz") for p in folder.rglob(name)}
        for one in sorted(rounds, key=lambda p: (re.sub(r"\d+$", "", p.name), int(re.search(r"\d*$", p.name)[0] or 0))):
            old, new = readings(before, one)
            same, other = same + (old == new), other + (old != new)
            print(f"{one.relative_to(folder.parent).as_posix():32} {'the same' if old == new else 'OTHER   '} {new}" + ("" if old == new else f"   before: {old}"), flush=True)
    print(f"{same + other} rounds, {same} the same, {other} other")


if __name__ == "__main__":
    main(Path(sys.argv[1]).resolve(), [Path(word).resolve() for word in sys.argv[2:]])
