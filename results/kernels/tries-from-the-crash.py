#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""tries-from-the-crash.py [--check]: each connection of repeats.txt whose question was said three times or more, with each try
timed from the crash and not from the comeback, and who had opened the connection. The crash is the machine's last packet on any
connection before the second try; the comeback ("back") is its first packet after that. "waited" is as in repeats.txt: the try
that the machine took came after it was back. Read from the captures alone. With --check, the output must be tries-from-the-crash.txt.
  python3 -I results/kernels/tries-from-the-crash.py > results/kernels/tries-from-the-crash.txt"""
import collections
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/rounds"))
import packets  # noqa: E402
import repeats  # noqa: E402

HERE = Path(__file__).resolve().parent
CUTS = (300, 500, 700, 900, 1000, 1100, 1200, 1500)


def ms(ns):
    return round(ns / 1e6)


def rows():
    """(capture, ports, waited, ms from the crash to back, the tries in ms from the crash, who opened the connection)."""
    listed = (HERE / "repeats.txt").read_text(encoding="utf-8").splitlines()[1:]
    names = [line.split(" | ")[0].strip() for line in listed if " | -" not in line]
    files = sorted({name.split(":")[0] if ".tar.xz:" in name else name + "/packets.pcap" for name in names})
    for name, packed, _ in repeats.captures(files):
        found = packets.read(SimpleNamespace(read_bytes=lambda p=packed: p))
        for ports in sorted({p for _, _, p, *_ in found}):
            said = [(number, size, when) for when, sent, of, _, number, _, size in found if sent and size and of == ports]
            numbers = [number for number, _, _ in said]
            if not said or numbers.count(most := max(numbers, key=numbers.count)) < 3:
                continue
            tries = [when for number, _, when in said if number == most]
            size = next(s for number, s, _ in said if number == most)
            back = min((w for w, sent, *_ in found if not sent and w > tries[1]), default=None)
            heard = min((w for w, sent, of, _, _, confirms, _ in found
                         if not sent and of == ports and w > tries[0] and confirms >= most + size), default=None)
            crash = max((w for w, sent, *_ in found if not sent and w < tries[1]), default=None)
            if back is None or heard is None or crash is None:
                continue
            waited = [w for w in tries if w < heard][-1] > back
            syn = [sent for _, sent, of, flags, *_ in found if of == ports and flags & 0x12 == 0x02]
            opener = "?" if not syn else "caller" if syn[0] else "machine"
            yield name, ports, waited, ms(back - crash), [ms(t - crash) for t in tries], opener


def text():
    table = list(rows())
    out = ["# capture | connection | how | ms from the crash until back | each try, ms from the crash | opened by"]
    for name, ports, waited, back, tries, opener in table:
        out.append(f"{name} | {ports[0]}-{ports[1]} | {'waited' if waited else 'at once'} | {back} | "
                   f"{' '.join(map(str, tries))} | {opener}")
    crashes = {row[0] for row in table}
    waited = [row for row in table if row[2]]
    out.append(f"# {len(table)} connections in {len(crashes)} crashes; {len(waited)} waited, in {len({r[0] for r in waited})} crashes")
    for cut in CUTS:
        # If a try that comes more than `cut` ms after the crash and before back were held, and an earlier one lost:
        right = sum(1 for _, _, w, back, tries, _ in table if w != any(cut <= t < back for t in tries))
        out.append(f"# if a try {cut} ms or more after the crash and before back were kept, and an earlier one lost: "
                   f"{right} of {len(table)} as it would say")
    for opener in ("caller", "machine", "?"):
        mine = [row for row in table if row[5] == opener]
        if mine:
            out.append(f"# opened by the {opener}: {sum(r[2] for r in mine)} of {len(mine)} waited")
    by = collections.defaultdict(list)
    for row in table:
        by[row[0]].append(row)
    for name, these in sorted(by.items()):
        if len({row[2] for row in these}) > 1:
            out.append(f"# both in one crash: {name}: waited {', '.join(r[5] for r in these if r[2])}; "
                       f"at once {', '.join(r[5] for r in these if not r[2])}")
    return "\n".join(out) + "\n"


if __name__ == "__main__":
    made = text()
    if sys.argv[1:] == ["--check"]:
        kept = (HERE / "tries-from-the-crash.txt").read_text(encoding="utf-8")
        sys.exit(0 if made == kept else "tries-from-the-crash.txt is not what the captures say now")
    sys.stdout.write(made)
