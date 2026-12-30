#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""What became of the two connections of each `lockup` round while a processor hung. held-back.py [<this folder>]

It reads the published lines and packets of the asking server and says for each connection: how long it was silent, how many packets came
from and went to the machine while the processor hung, which of them were sent again, and where the machine's own clock goes on more than
1 s more between two spoken lines than this server's clock does between their arrivals.

When the hang began: the panic line is heard late, because the dying Linux first writes all its earlier text to the slow console. The next
line after it has a later stamp of the kernel's clock, and the time between that stamp and the module's line is counted back from the
moment at which the panic line was heard. It has to come out shortly after the order, and the program says how long after."""
import json
import lzma
from pathlib import Path
import re
import struct
import sys

HERE = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parent


def data(path):
    packed = path.with_name(path.name + ".xz")
    return lzma.open(packed).read() if packed.exists() else path.read_bytes()


def packets(raw):
    """Time, sender, bytes of data and sequence number of each packet."""
    unit = {b"\x4d\x3c\xb2\xa1": 1e9, b"\xd4\xc3\xb2\xa1": 1e6}[raw[:4]]  # A capture says itself whether it counts in ns or in us
    at = 24
    while at + 16 <= len(raw):
        s, part, size, _ = struct.unpack("<IIII", raw[at:at + 16])
        ip = raw[at + 16:at + 16 + size]
        at += 16 + size
        tcp = ip[(ip[0] & 15) * 4:]
        yield s + part / unit, ip[12:16], struct.unpack(">H", ip[2:4])[0] - (ip[0] & 15) * 4 - (tcp[12] >> 4) * 4, struct.unpack(">I", tcp[4:8])[0]


def connection(folder, kind, silent, hang, back):
    lines = [line.split() for line in data(folder / f"{kind}.txt").decode().splitlines()]
    lines = [(int(w[1]) / 1e9, int(w[2]), float(w[7])) for w in lines if len(w) > 8]
    all_ = list(packets(data(folder / f"{kind}.pcap")))
    caller = all_[0][1]
    # The packets have the clock of the day and the lines the one since the start. The first data of the machine is the first line
    shift = next(p[0] for p in all_ if p[1] != caller and p[2]) - lines[0][0]
    panic = int(data(folder / "panics.txt").split()[0]) / 1e9 + shift
    start, high, tries, came, went, late = panic - back, {}, [], 0, 0, []
    for at, who, size, number in all_:
        mine, end = who == caller, number + size
        again = size > 0 and mine in high and (high[mine] - end) % 2**32 < 2**31
        if size and not again:
            high[mine] = end
        if start < at < start + hang:
            came, went = came + (not mine), went + mine
            if not mine and not size and any(who_ == "caller" for who_, _ in tries):
                late.append(f"{at - start:.1f}")
        if again and start < at < start + 100:
            tries.append(("caller" if mine else "machine", f"{at - start:.1f}"))
    print(f"  {kind:7} silent {silent / 1000:.1f} s; while the processor hung {came} packets came from the machine and {went} went to it")
    from_it = [at for at, who, _, _ in all_ if who != caller and at > start]
    print(f"          after its longest pause the machine was heard again {max(zip(from_it, from_it[1:]), key=lambda two: two[1] - two[0])[1] - start:.1f} s after the hang began")
    for side in ("caller", "machine"):
        mine = [when for who, when in tries if who == side]
        if mine:
            print(f"          the {side} sent something again, in s after the hang began: {', '.join(mine)}")
    if kind == "asks":
        print(f"          the machine acknowledged a repeated question while the processor hung: {'at ' + ', '.join(late) + ' s' if late else 'never'}")
    if kind == "listens":
        for a, b in zip(lines, lines[1:]):
            if (b[2] - a[2]) - (b[0] - a[0]) > 1:
                print(f"          line {b[1]} came {(b[0] - a[0]) * 1000:.3f} ms after line {a[1]}, and the machine's clock went on by {b[2] - a[2]:.3f} s")
        behind = [b[0] - b[2] - (lines[0][0] - lines[0][2]) for b in lines]
        held = [line[1] for line, by in zip(lines, behind) if by > 1]
        print(f"          lines that came more than 1 s late: {len(held)}" + (f", {held[0]} to {held[-1]}, by up to {max(behind):.1f} s" if held else ""))
        print(f"          from the first line to the last the machine's clock went on {lines[-1][2] - lines[0][2]:.3f} s and this server's {lines[-1][0] - lines[0][0]:.3f} s")


def main():
    for name in re.findall(r"lockup-\d", (HERE / "order.txt").read_text(encoding="utf-8")):
        folder = HERE / name
        if not (folder / "rounds.jsonl").exists():
            continue
        way = data(folder / "way.txt").decode(errors="replace")
        begin, processor = re.search(r"^\[ *([\d.]+)\] die: lockup: on processor (\d+)", way, re.M).groups()
        panic = re.search(r"^\[ *([\d.]+)\] Kernel panic - not syncing: Hard LOCKUP[^\n]*\n(?:(?!\[)[^\n]*\n)*\[ *([\d.]+)\]", data(folder / "console-A.txt").decode(errors="replace"), re.M)
        hang, back = float(panic[1]) - float(begin), float(panic[2]) - float(begin)
        row = json.loads((folder / "rounds.jsonl").read_text(encoding="utf-8").splitlines()[0])
        third = data(folder / "third-count.txt").decode().strip().splitlines()[-1]
        seconds = lambda clock: sum(float(part) * unit for part, unit in zip(clock.split(":"), (3600, 60, 1)))
        order = seconds(way[:12])
        print(f"{name}: processor {processor} hung for {hang:.1f} s; the third counter: {third}")
        print(f"  the panic line was heard {back - hang:.1f} s after the panic; the hang began {seconds(row['panic_utc']) - back - order:.1f} s after the order")
        connection(folder, "asks", row["silent_ms"], hang, back)
        connection(folder, "listens", row["listener_silent_ms"], hang, back)


if __name__ == "__main__":
    main()
