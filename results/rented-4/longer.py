#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Why was the caller of the judged machine silent for longer in some rounds? longer.py [<folder>] [<ms>]

It prints each round whose silence was at least that long (0 ms), and the numbers over all rounds. Written after the
rounds had begun: it is not in the plan of before.md, and count.py does not use it. It reads packets.pcap, which the
caller's computer recorded, so the folder has to be unpacked first: python3 raw.py unpack <folder> <new folder>.

The machine is the side that was silent for the longest time. While it stands, the caller's TCP sends an unanswered
question again and again, after pauses that double. Times are seconds after the last packet that came from the machine."""
import json
import statistics
import struct
import sys
from pathlib import Path


def packets(path):
    """Time, sender, ports, number and length of each TCP packet."""
    data, out = path.read_bytes(), []
    parts = 1e9 if struct.unpack("<I", data[:4])[0] == 0xA1B23C4D else 1e6
    skip = {1: 14, 113: 16, 276: 20}.get(struct.unpack("<I", data[20:24])[0], 0)
    at = 24
    while at < len(data):
        second, part, length, _ = struct.unpack("<4I", data[at:at + 16])
        ip = data[at + 16 + skip:at + 16 + length]
        at += 16 + length
        if len(ip) < 40 or ip[0] >> 4 != 4 or ip[9] != 6:
            continue
        head = (ip[0] & 15) * 4
        here, there, number, _, words = struct.unpack(">HHIIB", ip[head:head + 13])
        bytes_ = struct.unpack(">H", ip[2:4])[0] - head - (words >> 4) * 4
        out.append((second + part / parts, ip[12:16], here, there, number, bytes_))
    return out


def silence(rows):
    """The longest time between two packets of one side, and when it began."""
    return max(((b[0] - a[0], a[0]) for a, b in zip(rows, rows[1:])), default=(0.0, 0.0))


def look(path):
    rows = packets(path)
    sides = {who: [r for r in rows if r[1] == who] for who in {r[1] for r in rows}}
    machine = max(sides, key=lambda who: silence(sides[who]) if len(sides[who]) > 9 else (0.0, 0.0))
    away, began = silence(sides[machine])
    seen, again = set(), []
    for time, who, here, _, number, length in rows:
        if who == machine or not length or not began < time < began + 5:
            continue
        if (here, number) in seen:
            again.append(round(time - began, 2))
        seen.add((here, number))
    return away, sorted(set(again))


def main(words):
    folder = Path(words[0]) if words else Path(__file__).resolve().parent
    least, backs, long = float(words[1]) if words[1:] else 0.0, [], 0
    for one in sorted(p for p in folder.glob("[hp]-*") if p.is_dir()):
        said = [x for x in (one / "said.txt").read_text(encoding="utf-8", errors="replace").splitlines() if "-panic PASS" in x and "silent for" in x]
        found = list(one.glob("judged/*-panic/packets.pcap"))
        if len(found) != 1 or not said:
            sys.exit(f"{one.name}: no packets, or no word about the panic. Is the folder unpacked?")
        heard = int(said[0].split("silent for ")[1].split()[0])
        away, again = look(found[0])
        backs.append(away)
        long += heard > 3000
        if heard >= least:
            print(f"{one.name}: the caller heard nothing for {heard} ms. The machine sent again after {away:.2f} s. The caller had asked again after", *again or ["-"])
    print(f"{len(backs)} rounds. The machine sent again after {min(backs):.2f} to {max(backs):.2f} s, in half of them after {statistics.median(backs):.2f} s or less")
    print(f"in {long} of them the caller heard nothing for more than 3000 ms")
    if len(words) == 1 and len(backs) == 100:  # the whole folder, unpacked: the numbers that a text may name
        row = {"n": 100, "commit": "de53afe1b208c09a2c00ff13f55d13dd59431939", "run": "python3 results/rented-4/longer.py <the unpacked folder>"}
        for name, value, worst, unit in (
            ("again", round(max(backs), 2), round(min(backs), 2), "s until the machine itself sent again, by the packets at the caller, the longest of the rounds, worst: the shortest"),
            ("again-half", round(statistics.median(backs), 2), None, "s until the machine itself sent again, in half of the rounds this long or less"),
            ("over-three", long, None, "rounds in which the caller heard nothing for more than 3 s")):
            print("FACT " + json.dumps({"id": f"rented-4-{name}", "value": value, "unit": unit, "worst": worst, **row}))


if __name__ == "__main__":
    main(sys.argv[1:])
