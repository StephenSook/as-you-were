#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Counts a series again. It knows nothing of the loop that played it and uses no line of it: only what three witnesses wrote.

  count.py <folder>

  asks.txt       each line that came on the connection on which the caller asks: <asked at> <came at> <number asked> <the line>
  listens.txt    the same of the connection on which the caller only listens. The number is the one that was due
  asks.pcap, listens.pcap
                 the heads of all packets of each connection, as the caller's Linux saw them
  numbers.txt    the machine's own file. It wrote each line there, and its disk had it, before it sent the line
  console-*.txt  what the servers wrote on their consoles since the series began: how often each one panicked
  panics.txt     when each of them did, by the clock of the callers. panics.py saw it on the consoles

HELD means: one start of the machine and one of its program, and on each of the two connections, which was opened once, each number
in its place on both sides, every line that came is in the machine's file as it came, no page of its memory was ever wrong, and each
panic has a long silence of its own at its time. LOST names each thing that is not so. Any file but the consoles may be packed (.xz or .gz).
Exit code: 0 held, 1 lost, 2 a file is missing or is none of these."""
import gzip
import lzma
from pathlib import Path
import re
import struct
import sys

LINE = re.compile(r"(\d+) (\d+) ([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}) ([0-9a-f]{16}) (\d+\.\d{3}) (\d+) (\d+)")
START = re.compile(r"start ([0-9a-f-]{36}) ([0-9a-f]{16}) (\d+)")
DYING = 1000  # ms. For so long after a panic a last line of the dying Linux can still come.
LONG = 600  # ms. Each panic has made the callers wait longer, in 20 rounds of an earlier loop at least 951 ms.
MOST = 6  # So many faults of one kind are named. All are counted.


def read(folder, name):
    for end, opens in (("", open), (".xz", lzma.open), (".gz", gzip.open)):
        if (path := folder / (name + end)).exists():
            with opens(path, "rb") as file:
                return file.read()
    raise FileNotFoundError(name)


class Faults(dict):
    def add(self, kind, text):
        self.setdefault(kind, []).append(text)

    def lines(self):
        return [f"  {kind}, {len(found)} times: " + "; ".join(found[:MOST]) + (" ..." if len(found) > MOST else "") for kind, found in self.items()]


def of_the_caller(text, listens, faults):
    """Its lines in their order, its silences as their two ends in ns, and the starts that they name."""
    lines, silences, came_before, who = [], [], None, set()
    rows = text.splitlines()
    if listens and rows:
        if rows[-1].endswith(" stopped"):
            rows.pop()
        else:
            faults.add("it did not end in order", "no word of the machine that it stopped")
    for at, row in enumerate(rows, 1):
        _, came, number, line = row.split(" ", 3)
        if not (found := LINE.fullmatch(line)):
            faults.add("the caller got no line for its number", f"number {number}: {line[:80]}")
            continue
        count, asked, boot, run, _, _, wrong = found.groups()
        want = len(lines) + 1
        if int(count) != want:
            faults.add("a line came twice, or one is missing" , f"line {at} has the count {count} and not {want}")
        if int(asked) != int(number) or int(number) != at:
            faults.add("a line is for another number", f"line {at}: asked {number}, answered {asked}")
        if int(wrong):
            faults.add("the machine found wrong pages in its memory", f"line {at}: {wrong}")
        if came_before is not None:
            silences.append((came_before, int(came)))
        came_before = int(came)
        who.add((boot, run))
        lines.append(line)
    if len({boot for boot, _ in who}) != 1:
        faults.add("not one start of the machine answered", f"{len({boot for boot, _ in who})}")
    if len({run for _, run in who}) != 1:
        faults.add("not one start of its program answered", f"{len({run for _, run in who})}")
    return lines, silences, who


def of_the_machine(text, who, faults):
    """The machine's file: what it wrote for the caller that asks, and for the one that listens."""
    rows = text.split("\n")
    if rows.pop():
        faults.add("the machine's file ends in the middle of a line", "its last one")
    starts = [row for row in rows if START.fullmatch(row)]
    if len(starts) != 1 or rows[0] != starts[0] or {START.fullmatch(starts[0]).group(1, 2)} != who:
        faults.add("the machine's file has not one start, that of the lines that came", f"{len(starts)}")
    said = [row[4:] for row in rows if row.startswith("say ")]
    return [row for row in rows if not START.fullmatch(row) and not row.startswith("say ")], said, len(starts)


def compare(own, lines, faults):
    """The same lines, no other and none twice."""
    for at, (row, line) in enumerate(zip(own, lines), 1):
        if row != line:
            faults.add("the machine wrote another line than came", f"line {at}")
    if len(own) < len(lines):
        faults.add("lines came that are not in the machine's file", f"{len(lines) - len(own)}")
    if len(own) > len(lines):
        faults.add("lines in the machine's file never came", f"{len(own) - len(lines)}")


def of_the_packets(data, size, faults):
    """The connection by its packets: how often it was opened, whether anything ended it, and how many bytes the machine sent."""
    if data[:4] != b"\x4d\x3c\xb2\xa1":
        raise ValueError("a file of packets is not in the form that is read here")
    at, opened, ports, number, sent, packets, again, last, silences = 24, set(), set(), None, 0, 0, 0, None, []
    caller = None
    while at < len(data):
        seconds, rest, kept, length = struct.unpack_from("<4I", data, at)
        packet, at = data[at + 16:at + 16 + kept], at + 16 + kept
        inner = (packet[0] & 15) * 4
        source, target, sequence, _, words, flags = struct.unpack_from(">HHIIBB", packet, inner)
        carried = length - inner - (words >> 4) * 4
        packets += 1
        if flags & 2 and not flags & 16:  # It opens a connection. A repeat has the same number.
            opened.add((source, target, sequence))
            caller = source
        ports.add((source, target) if source == caller else (target, source))
        if flags & 4:
            faults.add("a packet broke the connection off", f"packet {packets}, from {'the caller' if source == caller else 'the machine'}")
        if flags & 1:
            faults.add("a packet ended the connection", f"packet {packets}, from {'the caller' if source == caller else 'the machine'}")
        if source != caller:
            if flags & 2:
                if number not in (None, sequence):
                    faults.add("the machine opened it a second time", f"packet {packets}")
                number = sequence
            elif carried and number is not None:
                end = (sequence + carried - number - 1) % 2**32
                if end <= sent or end > sent + 2**20:
                    again += 1
                else:
                    sent, moment = end, seconds * 1000 + rest / 1e6
                    if last is not None:
                        silences.append(moment - last)
                    last = moment
    if len(opened) != 1 or len(ports) != 1:
        faults.add("the packets show not one connection", f"{len(opened)} opened, {len(ports)} seen")
    if sent != size:
        faults.add("the machine's bytes in the packets are not those of the lines", f"{sent:,} and {size:,}")
    return packets, again, sent, silences


def silent(silences, panics, faults):
    """How long the caller heard nothing. Each panic must have a long silence of its own that touches its time: one that has none was
    not under this machine, or nothing of it was noticed. A long silence without a panic is a wait and no fault."""
    long = [(begin, end) for begin, end in silences if (end - begin) / 1e6 > LONG]
    its = []
    for number, (before, seen, name) in enumerate(panics, 1):
        found = next((one for one in long if one[0] <= seen + DYING * 10**6 and one[1] >= before), None)
        if found:
            long.remove(found)
            its.append((found[1] - found[0]) / 1e6)
        elif silences and silences[-1][1] < seen:
            faults.add("no line came after a crash", f"panic {number}, of server {name}")
        else:
            faults.add("a crash that this caller did not notice", f"panic {number}, of server {name}")
    others = [(end - begin) / 1e6 for begin, end in silences if (begin, end) in long or (end - begin) / 1e6 <= LONG]
    if not its:
        return f"no silence at a panic, the longest was {max(others, default=0):,.0f} ms"
    its.sort()
    middle = (its[(len(its) - 1) // 2] + its[len(its) // 2]) / 2
    return (f"{len(its)} silences at a panic, from {its[0]:,.0f} to {its[-1]:,.0f} ms, the middle {middle:,.0f}. "
            f"The longest other one: {max(others, default=0):,.0f} ms, and {len(long)} of them were over {LONG} ms")


def main(folder):
    machine, both, who, said = Faults(), {}, set(), []
    try:
        panics = {path.stem[-1]: len(re.findall(r"(?<!end )Kernel panic - not syncing", path.read_text(errors="replace"))) for path in sorted(folder.glob("console-?.txt"))}
        if not panics:
            raise FileNotFoundError("console-*.txt")
        seen = [(int(before), int(after), name) for before, after, name in map(str.split, read(folder, "panics.txt").decode().splitlines())]
        if {name: sum(one[2] == name for one in seen) for name in panics} != panics:
            machine.add("the consoles have other panics than those that were seen", f"{panics} and {[name for _, _, name in seen]}")
        for name in ("asks", "listens"):
            faults = Faults()
            lines, silences, its = of_the_caller(read(folder, f"{name}.txt").decode(), name == "listens", faults)
            if not lines:
                raise ValueError(f"{name}.txt: not one line came")
            # The machine's last word to the listener has eight bytes, and it is sent when the end was in order.
            size = sum(len(line) + 1 for line in lines) + (8 if name == "listens" and "it did not end in order" not in faults else 0)
            packets, again, sent, by_packets = of_the_packets(read(folder, f"{name}.pcap"), size, faults)
            both[name], who = (lines, faults), who | its
            said += [f"The connection that {name}: {len(lines):,} lines, the last with the count {LINE.fullmatch(lines[-1])[1]}, and {packets:,} packets. "
                     f"The machine sent {sent:,} bytes, and {again} packets of it a second time.",
                     f"  {silent(silences, seen, faults)}. By the packets the longest was {max(by_packets, default=0):,.0f} ms."]
        asked, spoken, starts = of_the_machine(read(folder, "numbers.txt").decode(), who, machine)
    except (OSError, ValueError, IndexError, struct.error, EOFError, lzma.LZMAError) as error:
        print(f"NOT COUNTED: {type(error).__name__}: {error}")
        return 2
    for own, (lines, faults) in zip((asked, spoken), both.values()):
        compare(own, lines, faults)
    lines = both["asks"][0]
    up = [float(LINE.fullmatch(line)[5]) for line in (lines[0], lines[-1])]
    print("\n".join(said))
    print(f"The machine's file has {starts} start, {len(asked):,} lines for the one and {len(spoken):,} for the other.")
    print(f"The machine was up for {up[0]:,.0f} s at the first line and for {up[1]:,.0f} s at the last, and looked at its memory {LINE.fullmatch(lines[-1])[6]} times.")
    print(f"The servers panicked {sum(panics.values())} times: " + ", ".join(f"{name} {times}" for name, times in panics.items()) + ".")
    every = [("the machine", machine), *((f"the connection that {name}", faults) for name, (_, faults) in both.items())]
    for what, faults in every:
        print("\n".join([f"{'LOST' if faults else 'HELD'}: {what}", *faults.lines()]))
    lost = any(faults for _, faults in every)
    print("LOST" if lost else "HELD")
    return 1 if lost else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(Path(sys.argv[1])))
