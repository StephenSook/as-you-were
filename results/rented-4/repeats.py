#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Which sending of an open question did the machine confirm after the crash? repeats.py [<folder>] [<round>...]

The caller asks over two connections. A question is open when the machine's TCP has not confirmed it as the server stops.
The caller's TCP then sends it again and again, after pauses that double. Each sending has a time stamp of its own, and a
confirmation names the one that it is for (RFC 7323). So the packets that the caller's computer recorded say which
sending the machine had: the first, or a repeat. They do not say where a sending was lost.

It reads the packed files, checked against raw.txt. Written after the rounds, like longer.py: it is not in the plan of
before.md, and count.py does not use it. Times are seconds after the machine's last packet before its long silence."""
import re
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from raw import contents  # noqa: E402

LONG = 3000  # ms


def packets(data):
    """(time, sender, ports, number, confirmed or None, length, stamps or None) of each TCP packet."""
    parts = 1e9 if struct.unpack("<I", data[:4])[0] == 0xA1B23C4D else 1e6
    skip = {1: 14, 101: 0, 113: 16, 276: 20}[struct.unpack("<I", data[20:24])[0]]
    at = 24
    while at < len(data):
        second, part, length, _ = struct.unpack("<4I", data[at:at + 16])
        ip = data[at + 16 + skip:at + 16 + length]
        at += 16 + length
        if len(ip) < 40 or ip[0] >> 4 != 4 or ip[9] != 6:
            continue
        tcp = ip[(ip[0] & 15) * 4:]
        here, there, number, confirmed, words, flags = struct.unpack(">HHIIBB", tcp[:14])
        head, stamps, i = (words >> 4) * 4, None, 20
        while i < head and tcp[i]:
            if tcp[i] == 8:
                stamps = struct.unpack(">II", tcp[i + 2:i + 10])
            i += 1 if tcp[i] == 1 else max(tcp[i + 1], 2)
        size = struct.unpack(">H", ip[2:4])[0] - (ip[0] & 15) * 4 - head
        yield second + part / parts, ip[12:16], (here, there), number, confirmed if flags & 16 else None, size, stamps


def after(a, b):
    """a - b of two TCP numbers, which begin again at 0 after 2**32."""
    return ((a - b + 2**31) & 0xFFFFFFFF) - 2**31


def look(data):
    """For each connection with an open question: the times of its sendings, and which one the machine confirmed."""
    rows = list(packets(data))
    sent = {who: sum(r[5] for r in rows if r[1] == who) for who in {r[1] for r in rows}}
    machine = max(sent, key=sent.get)  # its answers are longer than the questions
    times = [r[0] for r in rows if r[1] == machine]
    away, stop = max((b - a, a) for a, b in zip(times, times[1:]))
    found = []
    for ports in sorted({r[2] for r in rows if r[1] == machine}):
        theirs = [r for r in rows if r[1] == machine and r[2] == ports and r[4] is not None]
        asked = [r for r in rows if r[1] != machine and r[2] == ports[::-1] and r[5]]
        before = [r[4] for r in theirs if r[0] <= stop]
        if not before or not asked:
            continue
        known = max(before, key=lambda n: after(n, asked[0][3]))
        ends = [after(r[3], known) + r[5] for r in asked if r[0] < stop + away]
        if max(ends) <= 0:
            continue
        end = (known + max(ends)) & 0xFFFFFFFF
        sendings = [r for r in asked if (r[3] + r[5]) & 0xFFFFFFFF == end]
        word = next(r for r in theirs if after(r[4], end) >= 0)
        sendings = [r for r in sendings if r[0] < word[0]]
        which, = (n for n, r in enumerate(sendings) if r[6][0] == word[6][1])
        found.append(([round(r[0] - stop, 2) for r in sendings], which))
    return found


def rounds(folder, names=()):
    """name -> (ms that the caller heard nothing, what look() says) of these rounds, or of all 100."""
    heard = {}
    for one in sorted(folder.glob("h-*")):
        said, = re.findall(r"-panic PASS.* silent for (\d+)", (one / "said.txt").read_text(encoding="utf-8", errors="replace"))
        heard[one.name] = int(said)
    return {name.split("/")[0]: (heard[name.split("/")[0]], look(data)) for name, data in contents(folder)
            if re.fullmatch(r"h-\d+/judged/\d+-panic/packets\.pcap", name) and (not names or name.split("/")[0] in names)}


def main(words):
    folder = Path(words[0]) if words else Path(__file__).resolve().parent
    found = rounds(folder, words[1:])
    for name, (ms, seen) in sorted(found.items()):
        told = [f"sent at {' '.join(map(str, times))}, and the machine confirmed sending {which + 1}" for times, which in seen]
        print(f"{name}: the caller heard nothing for {ms} ms.", "; ".join(told) or "no question was open")
    short = {name: seen for name, (ms, seen) in found.items() if ms <= LONG}
    long = {name: seen for name, (ms, seen) in found.items() if ms > LONG}
    for kind, some in ((f"up to {LONG} ms", short), (f"more than {LONG} ms", long)):
        none = sum(not seen for seen in some.values())
        first = [seen for seen in some.values() if seen and all(which == 0 for _, which in seen)]
        later = [[(times, which) for times, which in seen if which] for seen in some.values()]
        later = [seen for seen in later if seen]
        print(f"{kind}: {len(some)} rounds. In {none} no question was open. In {len(first)} the machine confirmed the first sending of each open "
              f"question. In {len(later)} it confirmed a repeat of one")
        if first:
            last = [max(times[-1] for times, _ in seen) for seen in first]
            print(f"  the first sending was enough: the last repeat was sent at {min(last)} to {max(last)} s")
        if later:
            all_ = [(which + 1, times[which]) for seen in later for times, which in seen]
            print(f"  a repeat was needed: sending {' or '.join(map(str, sorted({n for n, _ in all_})))}, sent at {min(t for _, t in all_)} to {max(t for _, t in all_)} s")


if __name__ == "__main__":
    main(sys.argv[1:])
