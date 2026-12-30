"""Read one caller's recordings. See RULES.md for thresholds and assumptions.

HELD through N requires complete agreeing histories, one identity, continuous
TCP, no reported bad page in the inferred error field and replies across all
N observed pauses, including a full second of follow-up and a clean end.
LOST requires a witnessed break in service, identity, history, TCP or memory.
Name the first affected order, not a cause. NOT KNOWN means evidence is
short, damaged or ambiguous and there is no independent proof of loss.
"""

from __future__ import annotations

import gzip
import struct
import sys
import zlib
from array import array
from bisect import bisect_left, bisect_right
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from statistics import median

SECOND = 1_000_000_000
MS = 1_000_000
MASK = (1 << 32) - 1
LIMIT = (1 << 63) - 1
READ_ERRORS = (OSError, EOFError, ValueError, OverflowError, zlib.error)


def ms(ns):
    return f"{ns / MS:.3f}"


def yes(value):
    return "yes" if value else "no"


@dataclass
class Panic:
    start: int
    end: int
    server: str


class Report:
    def __init__(self):
        self.orders = []
        self.losses = {}
        self.doubts = {}
        self.counts = Counter()

    def lost(self, when, what, detail=""):
        self.counts[what] += 1
        if what not in self.losses or when < self.losses[what][0]:
            self.losses[what] = (when, detail)

    def unsure(self, what, detail=""):
        self.doubts.setdefault(what, detail)

    def location(self, when):
        if when == LIMIT or not self.orders:
            return "panic number unknown"
        n = bisect_right([p.start for p in self.orders], when)
        return f"panic {n}" if n else "before panic 1"

    def finish(self):
        for what, (when, detail) in self.losses.items():
            print(f"Break ({self.location(when)}) {what} x{self.counts[what]} {detail}".rstrip())
        for what, detail in self.doubts.items():
            print(f"Uncertain {what} {detail}".rstrip())
        if self.losses:
            first = min(t for t, _ in self.losses.values())
            place = self.location(first)
            reasons = [w for w, (t, _) in self.losses.items() if self.location(t) == place]
            print(f"LOST {place}, " + ", ".join(reasons))
        elif self.doubts:
            print("NOT KNOWN " + ", ".join(self.doubts))
        else:
            print(f"HELD through {len(self.orders)}")


def natural(token):
    if not token.isdigit() or len(token) > 19 or (value := int(token)) > LIMIT:
        raise ValueError("invalid unsigned number")
    return value


def uptime(token):
    whole, dot, fraction = token.partition(b".")
    if not dot or len(fraction) != 3:
        raise ValueError("expected uptime in seconds with three decimals")
    value = natural(whole) * SECOND + natural(fraction) * MS
    if value > LIMIT:
        raise ValueError("uptime too large")
    return value


def records(path):
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rb") as f:
        for i, raw in enumerate(f, 1):
            if not raw.endswith(b"\n"):
                raise ValueError(f"cut off at line {i}")
            if not raw.isascii() or not raw.strip():
                raise ValueError(f"bad text at line {i}")
            yield i, raw.split()


def read_orders(path, report):
    try:
        for i, fields in records(path):
            a, b, server = fields
            p = Panic(natural(a), natural(b), server.decode())
            if len(server) != 1 or not server.isalpha() or p.start > p.end:
                raise ValueError(f"bad panic at line {i}")
            if report.orders and p.start <= report.orders[-1].end:
                raise ValueError(f"overlapping or unordered panics at line {i}")
            report.orders.append(p)
    except READ_ERRORS as e:
        report.unsure("bad panics.txt", str(e))
    if not report.orders:
        report.unsure("no recorded panic")
    letters = Counter(p.server for p in report.orders)
    print("Panics", len(report.orders), " ".join(f"{k}={v}" for k, v in letters.items()))


class Identity:
    def __init__(self, name, report):
        self.name, self.report = name, report
        self.boots, self.programs = set(), set()
        self.last = None
        self.changes = 0

    def observe(self, pair, line, when):
        self.boots.add(pair[0])
        self.programs.add(pair[1])
        if self.last and pair != self.last:
            self.changes += 1
            for label, old, new in zip(("Linux", "program"), self.last, pair):
                if old != new:
                    change = f"line {line} {old.decode()} -> {new.decode()}"
                    print(f"  {self.name} {label} change {change}")
                    self.report.lost(when, f"{self.name} {label} changed", change)
        if self.last is None:
            print(f"{self.name} first Linux {pair[0].decode()} program {pair[1].decode()}")
        self.last = pair

    def summary(self):
        print(f"{self.name} Linux ids={len(self.boots)} program ids={len(self.programs)}"
              f" identity transitions={self.changes}")


class Series:
    """Check a number series in file order, independently of the other copies."""

    def __init__(self, name, report):
        self.name, self.report = name, report
        self.seen = set()
        self.count = self.last = self.duplicates = self.reversals = self.steps = 0
        self.high = self.bad = self.checks = self.check = 0
        self.peak6 = 0
        self.first6 = None
        self.prev_up = self.prev_check_up = None
        self.periods = []

    def observe(self, fields, line, when):
        number, count, boot, program, clock, field6, field7 = fields
        n, c = natural(number), natural(count)
        up, progress, bad = uptime(clock), natural(field6), natural(field7)
        if not n:
            raise ValueError(f"zero number at line {line}")
        where = f"line {line} #{n}"
        if c != n:
            self.report.lost(when, self.name + " count mismatch", f"{where} count={c}")
        if n in self.seen:
            self.duplicates += 1
            self.report.lost(when, self.name + " duplicate", where)
        if n < self.last:
            self.reversals += 1
            self.report.lost(when, self.name + " out of order", f"{where} after #{self.last}")
        if n != self.last + 1:
            self.steps += 1
            if n > self.last + 1:
                self.report.lost(when, self.name + " number jump", f"{where} after #{self.last}")
        if self.prev_up is not None and up < self.prev_up:
            self.report.lost(when, self.name + " uptime reversed", where)
        if progress != self.check:
            if self.first6 is None:
                self.first6 = n
            self.peak6 = max(progress, self.peak6)
            if self.prev_check_up is not None:
                self.periods.append(up - self.prev_check_up)
            if progress < self.check or progress - self.check > 1 + (up - (self.prev_up or 0)) // SECOND:
                self.report.unsure(self.name + " unusual field 6 step", where)
            self.prev_check_up = up
            self.checks += 1
        if bad:
            self.report.lost(when, self.name + " wrong page", f"{where} field 7={bad}")
        self.bad = max(self.bad, bad)
        self.check = progress
        self.prev_up = up
        self.count += 1
        self.last = n
        self.high = max(self.high, n)
        self.seen.add(n)
        return n, (boot, program), up

    def summary(self):
        missing = self.high - len(self.seen)
        print(f"{self.name} rows={self.count} highest={self.high} missing={missing}"
              f" duplicate={self.duplicates} reversed={self.reversals} non-unit steps={self.steps}")
        period = f" median step interval={ms(median(self.periods))} ms" if self.periods else ""
        first = f" first nonzero #{self.first6}" if self.first6 else ""
        print(f"  field 6 max={self.peak6}{first}, changes={self.checks}{period},"
              f" field 7 max={self.bad}")
        if not self.count:
            self.report.unsure(self.name + " empty")
        self.seen.clear()


class Caller:
    def __init__(self, name, report):
        self.name, self.report = name, report
        self.series = Series(name, report)
        self.identity = Identity(name, report)
        self.sent, self.times, self.numbers, self.up, self.ends = (array("q") for _ in range(5))
        self.request_ends = array("q")
        self.rows = Counter()
        self.status = "EOF"
        self.end = self.out_bytes = self.echo_errors = 0
        self.complete = False

    def read(self, path):
        i = 0
        try:
            for i, parts in records(path):
                if self.status != "EOF" or len(parts) < 4:
                    raise ValueError("unexpected record")
                sent, received, requested = map(natural, parts[:3])
                if sent < self.end or received < sent:
                    self.report.unsure(self.name + " caller times out of order", f"line {i}")
                self.end = received
                fields = parts[3:]
                if fields == [b"stopped"] or fields[0].endswith(b"Error:"):
                    self.status = fields[0].decode().rstrip(":")
                    print(f"{self.name} terminal line {i} #{requested} {' '.join(x.decode() for x in fields)}")
                    if self.status != "stopped":
                        self.report.lost(received, f"{self.name} {self.status}", f"waiting for #{requested}")
                    if requested != self.series.last + 1:
                        self.report.unsure(self.name + " unexpected terminal number")
                    continue
                n, pair, up = self.series.observe(fields, i, received)
                self.identity.observe(pair, i, received)
                if requested != n:
                    self.echo_errors += 1
                    self.report.lost(received, self.name + " echo mismatch", f"line {i} {requested} vs {n}")
                row = b" ".join(fields)
                self.rows[row] += 1
                self.out_bytes += len(parts[2]) + 1
                self.request_ends.append(self.out_bytes)
                self.ends.append((self.ends[-1] if self.ends else 0) + len(row) + 1)
                self.sent.append(sent)
                self.times.append(received)
                self.numbers.append(n)
                self.up.append(up)
            self.complete = True
        except READ_ERRORS as e:
            self.report.unsure(f"bad {path.name}", f"near line {i} ({e})")
        self.identity.summary()
        self.series.summary()
        print(f"  caller number mismatches={self.echo_errors} end={self.status}")
        if self.name == "listens" and self.status == "EOF":
            self.report.unsure("missing listens completion")
        if self.name == "asks" and self.status == "stopped":
            self.report.unsure("unexpected asks stop")

    def at(self, number):
        if not self.times:
            return LIMIT
        j = bisect_left(self.numbers, number)
        return self.times[j] if j < len(self.times) else self.end


def read_disk(path, callers, report):
    identity = Identity("disk", report)
    series = [Series("disk " + c.name, report) for c in callers]
    extra = [0, 0]
    first_extra = [None, None]
    last_extra = [None, None]
    starts = i = previous = 0
    complete = False
    try:
        for i, parts in records(path):
            if parts[0] == b"start":
                _, boot, program, marker = parts
                natural(marker)
                starts += 1
                print(f"disk start {starts} line {i} after {series[0].count} asks"
                      f" and {series[1].count} says, marker={marker.decode()}")
                if starts > 1:
                    report.lost(previous or LIMIT, "disk restart", f"line {i}, time bounded by preceding rows")
                identity.observe((boot, program), i, previous or LIMIT)
                continue
            if not starts:
                report.unsure("disk data before start")
            k = int(parts[0] == b"say")
            c = callers[k]
            fields = parts[k:]
            when = c.at(natural(fields[0]))
            n, pair, _ = series[k].observe(fields, i, when)
            identity.observe(pair, i, when)
            row = b" ".join(fields)
            if c.rows[row]:
                c.rows[row] -= 1
                if not c.rows[row]:
                    del c.rows[row]
                previous = max(previous, when)
            else:
                extra[k] += 1
                first_extra[k] = first_extra[k] or n
                last_extra[k] = n
        complete = True
    except READ_ERRORS as e:
        report.unsure("bad numbers.txt.gz", f"near line {i} ({e})")
    identity.summary()
    print(f"disk starts={starts}")
    if not starts:
        report.unsure("no disk start")
    for k, c in enumerate(callers):
        s = series[k]
        s.summary()
        unmatched = sum(c.rows.values())
        first = int(next(iter(c.rows)).split()[0]) if c.rows else None
        print(f"  {c.name} exact matches={c.series.count - unmatched}"
              f" caller only={unmatched}" + (f" first #{first}" if first else "")
              + f" disk only={extra[k]}" + (f" #{first_extra[k]}..{last_extra[k]}" if extra[k] else ""))
        if unmatched or extra[k]:
            n = min(x for x in (first, first_extra[k]) if x is not None)
            what = c.name + " disk disagreement"
            if n <= min(s.high, c.series.high) or (complete and c.complete and c.status.endswith("Error")):
                report.lost(c.at(n), what, f"first #{n}")
            else:
                report.unsure(c.name + " unmatched suffix", f"first #{n}")
        c.rows.clear()
    boots = identity.boots.union(*(c.identity.boots for c in callers))
    programs = identity.programs.union(*(c.identity.programs for c in callers))
    print(f"Combined Linux ids={len(boots)} program ids={len(programs)}")
    histories = series + [c.series for c in callers]
    if any(s.count for s in histories):
        progress = max(s.peak6 for s in histories)
        bad = max(s.bad for s in histories)
        print(f"Wrong page reported in field 7={yes(bad)} (max {bad})."
              f" If both fields count errors={yes(progress or bad)} (field 6 max {progress}).")
        print("Verdict treats field 6 as progress and field 7 as errors. The fields have no labels.")


# Classic pcap. The recorder saved IP and TCP headers but usually no payload.
SYN, ACK, RST, FIN = 2, 16, 4, 1
MAGIC = {
    b"\x4d\x3c\xb2\xa1": ("<", 1),
    b"\xa1\xb2\x3c\x4d": (">", 1),
    b"\xd4\xc3\xb2\xa1": ("<", 1000),
    b"\xa1\xb2\xc3\xd4": (">", 1000),
}


def packets(path):
    with path.open("rb") as f:
        header = f.read(24)
        if len(header) != 24 or header[:4] not in MAGIC:
            raise ValueError("bad or short pcap header")
        order, scale = MAGIC[header[:4]]
        major, minor, _, _, snap, link = struct.unpack_from(order + "HHIIII", header, 4)
        if (major, minor) != (2, 4) or link not in (101, 228, 1):
            raise ValueError("unsupported version or link type")
        record = struct.Struct(order + "IIII")
        tcp = struct.Struct("!HHIIBB")
        ip = 14 if link == 1 else 0
        while h := f.read(16):
            if len(h) != 16:
                raise ValueError("cut off packet header")
            sec, tick, size, original = record.unpack(h)
            if tick * scale >= SECOND or not ip + 40 <= size <= min(snap, original, 65535 + ip):
                raise ValueError("invalid timestamp or captured length")
            raw = f.read(size)
            if len(raw) != size:
                raise ValueError("cut off packet body")
            if ip and raw[12:14] != b"\x08\x00":
                raise ValueError("expected IPv4 Ethernet")
            ihl = (raw[ip] & 15) * 4
            total, _, fragment = struct.unpack_from("!HHH", raw, ip + 2)
            if raw[ip] >> 4 != 4 or ihl < 20 or fragment & 0x3fff or raw[ip + 9] != 6:
                raise ValueError("expected unfragmented IPv4 TCP")
            if ip + total != original or ip + ihl + 20 > size:
                raise ValueError("bad IP length or incomplete TCP header")
            sport, dport, seq, ack, off, flags = tcp.unpack_from(raw, ip + ihl)
            thl = (off >> 4) * 4
            if thl < 20 or ip + ihl + thl > size:
                raise ValueError("bad TCP header length")
            source = (raw[ip+12:ip+16], sport)
            dest = (raw[ip+16:ip+20], dport)
            yield (sec * SECOND + tick * scale, source, dest, seq, ack, flags,
                   total - ihl - thl, original - size)


def distance(a, b):
    """Signed TCP sequence distance in the current 32 bit window."""
    return ((a - b + 2**31) & MASK) - 2**31


class Direction:
    """Union of half-open spans. Keep only the holes behind the high mark."""

    def __init__(self):
        self.base = None
        self.high = self.overlap = self.payload = self.repeats = self.syns = self.fins = 0
        self.holes = []
        self.max_ack = 0
        self.first_data = self.last_data = None

    def add(self, seq, size, flags, t):
        if self.base is None:
            self.base = seq
        syn, fin = bool(flags & SYN), bool(flags & FIN)
        self.syns += syn
        self.fins += fin
        if size:
            if self.first_data is None:
                self.first_data = t
            self.last_data = t
        start = self.high + distance(seq, self.base + self.high)
        width = size + syn + fin
        if not width:
            return 0, start
        end = start + width
        if start < 0:
            raise ValueError("span before initial sequence")
        fresh = max(0, end - max(self.high, start))
        if start > self.high:
            self.holes.append((self.high, start, t))
        elif start < self.high and self.holes:
            keep = []
            for a, b, when in self.holes:
                if a >= end or b <= start:
                    keep.append((a, b, when))
                    continue
                fresh += min(b, end) - max(a, start)
                if a < start:
                    keep.append((a, start, when))
                if b > end:
                    keep.append((end, b, when))
            self.holes = keep
        self.high = max(self.high, end)
        self.overlap += width - fresh
        if size:
            self.repeats += fresh < width
            self.payload += max(0, fresh - syn - fin)
        return fresh, end - fin - 1  # count payload bytes from just after SYN


def endpoint(pair):
    return ".".join(map(str, pair[0])) + "/" + str(pair[1])


class Capture:
    def __init__(self, caller):
        self.c = caller
        self.name, self.report = caller.name, caller.report
        self.dirs = (Direction(), Direction())
        self.raw, self.fresh, self.ends = (array("q") for _ in range(3))
        self.request_offsets = array("q")
        self.controls = []
        self.pair = None
        self.first = self.end = self.count = self.omitted = 0
        self.resets = self.changes = self.extra = self.openings = 0
        self.close = self.reset = self.broken = None
        self.shake = 0
        self.offset = None
        self.error = 0
        self.events = {}

    def fault(self, when, reason, detail):
        self.events.setdefault(reason, (when, detail))
        self.broken = when if self.broken is None else min(self.broken, when)

    def read(self, path):
        tx, rx = self.dirs
        request = 0
        try:
            for t, src, dst, seq, ack, flags, size, omitted in packets(path):
                self.count += 1
                self.omitted += omitted
                if t < self.end:
                    raise ValueError("packet clock goes backwards")
                self.end = t
                if self.pair is None:
                    self.first = t
                    self.pair = (src, dst) if not flags & ACK else (dst, src)
                if (src, dst) == self.pair:
                    side = 0
                elif (dst, src) == self.pair:
                    side = 1
                else:
                    self.changes += 1
                    self.fault(t, "endpoints changed", f"packet {self.count} {endpoint(src)} to {endpoint(dst)}")
                    if self.changes <= 8:
                        print(f"  {self.name} outside original connection, packet {self.count}"
                              f" {endpoint(src)} to {endpoint(dst)} data={size} seq={seq}"
                              f" ACK={ack} RST={int(bool(flags & RST))} SYN={int(bool(flags & SYN))}")
                        if dst == self.pair[0] and size and rx.last_data is not None:
                            expected = (rx.base + rx.high) & MASK
                            print(f"  after {ms(t-rx.last_data)} ms, next expected seq={expected}."
                                  " Different source port or address. Excluded from connection gaps.")
                    continue
                d, peer = self.dirs[side], self.dirs[1-side]
                detail = f"packet {self.count} " + ("in" if side else "out")
                if flags & RST:
                    self.resets += 1
                    self.fault(t, "reset", detail)
                    if self.reset is None:
                        self.reset = t
                if flags & SYN:
                    self.openings += not bool(flags & ACK)
                    if self.shake == 3 or (d.base is not None and seq != d.base):
                        self.extra += 1
                        self.fault(t, "second opening", detail)
                    if side == 0 and not flags & ACK and not self.shake:
                        self.shake = 1
                    elif (side == 1 and flags & ACK and self.shake == 1
                          and ack == (tx.base + 1) & MASK):
                        self.shake = 2
                elif (side == 0 and self.shake == 2 and flags & ACK
                      and ack == (rx.base + 1) & MASK and seq == (tx.base + 1) & MASK):
                    self.shake = 3
                if flags & ACK and peer.base is not None:
                    seen = peer.high + distance(ack, peer.base + peer.high)
                    peer.max_ack = max(peer.max_ack, seen)
                if self.close is not None and size:
                    self.fault(self.close, "early FIN", f"data follows FIN at {detail}")
                if flags & FIN and self.close is None:
                    self.close = t
                fresh, end = d.add(seq, size, flags, t)
                if side and size:
                    self.raw.append(t)
                    if fresh:
                        self.fresh.append(t)
                        self.ends.append(end)
                elif size and fresh:
                    if self.name == "listens":
                        self.controls.append(fresh)
                    else:
                        while request < len(self.c.sent) and self.c.request_ends[request] < end:
                            request += 1
                        if request < len(self.c.sent) and self.c.request_ends[request] == end:
                            self.request_offsets.append(t - self.c.sent[request])
        except READ_ERRORS as e:
            self.report.unsure(f"bad {path.name}", f"near packet {self.count+1} ({e})")
        if self.shake != 3:
            self.report.unsure(self.name + " incomplete TCP opening")
        self.align()
        self.check()
        self.summary()

    def align(self):
        # Normal case is one packet per line. Match end byte offsets as
        # well so an old packet or a split reply cannot shift all the pairs.
        c = self.c
        offsets = []
        j = 0
        for t, end in zip(self.fresh, self.ends):
            while j < len(c.ends) and c.ends[j] < end:
                j += 1
            if j < len(c.ends) and c.ends[j] == end:
                offsets.append(c.times[j] - t)
        method = "byte ends"
        if len(offsets) * 2 < len(c.times) and len(self.fresh) == len(c.times) + (c.status == "stopped"):
            offsets = [a-b for a, b in zip(c.times, self.fresh)]
            method = "ordinal fallback"
            self.report.unsure(self.name + " few matching byte ends")
        if not offsets:
            self.report.unsure(self.name + " cannot align clocks")
            return
        self.offset = round(median(offsets))
        deviations = sorted(abs(v - self.offset) for v in offsets)
        self.error = deviations[len(deviations)*99//100]
        print(f"{self.name} clock add {self.offset} ns by {len(offsets)} {method},"
              f" residual p99={ms(self.error)} max={ms(deviations[-1])} ms")
        if self.error > 5 * MS or len(offsets) < 2 or len(offsets)*2 < len(c.times):
            self.report.unsure(self.name + " weak clock alignment")

    def clock(self, t):
        return t + self.offset if self.offset is not None else LIMIT

    def check(self):
        c = self.c
        tx, rx = self.dirs
        for name, d in zip(("out", "in"), self.dirs):
            if d.holes:
                a, b, t = d.holes[0]
                self.fault(t, f"{name} sequence gap", f"relative bytes [{a},{b})")
            if d.max_ack > d.high:
                self.report.unsure(f"{self.name} {name} ACK beyond capture", f"by {d.max_ack-d.high} bytes")
        if self.close is not None and self.clock(self.close) + MS < c.end:
            self.fault(self.close, "early FIN", "before last caller record")
        if self.close is not None:
            self.broken = min(self.close, self.broken if self.broken is not None else self.close)
        for name, (t, detail) in self.events.items():
            self.report.lost(self.clock(t), f"{self.name} TCP {name}", detail)
        self.expected = (c.ends[-1] if c.ends else 0) + (8 if c.status == "stopped" else 0)
        if self.expected != rx.payload:
            self.report.unsure(self.name + " packet/line byte totals differ",
                               f"in={rx.payload} text={self.expected}")
        if self.name == "asks" and c.status == "EOF":
            if tx.payload != c.out_bytes:
                self.report.unsure("asks request byte totals differ", f"out={tx.payload} text={c.out_bytes}")
            if rx.max_ack < rx.high - rx.fins:
                self.report.unsure("asks missing final acknowledgement")
        if self.name == "listens" and c.status == "stopped" and tx.payload != 12:
            self.report.unsure("listens control length differs", f"out={tx.payload} expected 7+5")

    def summary(self):
        tx, rx = self.dirs
        pair = " to ".join(map(endpoint, self.pair)) if self.pair else "unknown"
        print(f"{self.name} TCP {pair} packets={self.count} changed={self.changes}"
              f" SYN={self.openings} SYN+ACK={rx.syns} handshake={yes(self.shake == 3)}"
              f" extra opens={self.extra} RST={self.resets} FIN out/in={tx.fins}/{rx.fins}")
        for name, d in zip(("out", "in"), self.dirs):
            missing = sum(b-a for a, b, t in d.holes)
            print(f"  {name} ISN={d.base} span={d.high} payload={d.payload} overlap={d.overlap}"
                  f" repeated data packets={d.repeats} holes={len(d.holes)} missing bytes={missing}")
        print(f"  incoming data packets={len(self.raw)} with new bytes={len(self.fresh)}"
              f" text bytes={self.expected} capture omitted={self.omitted} bytes")
        if self.request_offsets and self.offset is not None:
            delays = [x + self.offset for x in self.request_offsets]
            print(f"  request packet ends matched={len(delays)}/{len(self.c.sent)}"
                  f" packet minus send median={ms(median(delays))} ms")
        if self.controls:
            print(f"  listener sent data, new spans={len(self.controls)},"
                  f" first sizes in bytes={self.controls[:8]}")
        if self.name == "listens" and self.c.status == "stopped":
            print("  incoming text length includes 8 bytes for stopped and its newline")
        if self.reset is not None and rx.last_data is not None:
            print(f"  first RST minus last data={ms(self.reset - rx.last_data)} ms")
        if self.close is not None and rx.last_data is not None:
            print(f"  first FIN minus last data={ms(self.close - rx.last_data)} ms")

    def alive(self, p):
        if self.offset is None or self.shake != 3 or not self.c.times or not self.raw:
            return False
        return (max(self.c.times[0], self.clock(self.raw[0])) < p.start
                <= min(self.c.end, self.clock(self.end))
                and (self.broken is None or self.clock(self.broken) >= p.start))

    def through(self, p):
        if not self.alive(p):
            return False
        end = self.clock(self.broken) if self.broken is not None else LIMIT
        j = bisect_right(self.c.times, p.end)
        k = bisect_right(self.fresh, p.end - self.offset)
        return (j < len(self.c.times) and k < len(self.fresh)
                and max(self.c.times[j], self.clock(self.fresh[k])) < end)


@dataclass
class Gap:
    i: int
    length: int
    offset: int
    onset: str
    censored: bool


class Timing:
    def __init__(self, label, times, end, orders, offset=0, uncertainty=0):
        self.label = label
        self.matches = []
        self.ordinary = {}
        self.normal = 0
        self.outside = None
        if not times or offset is None:
            self.matches = [None] * len(orders)
            return
        gaps = array("q", (times[j]-times[j-1] for j in range(1, len(times))))
        if gaps:
            self.normal = median(gaps)
        threshold = max(100 * MS, self.normal * 5)
        used = set()
        for n, p in enumerate(orders):
            lo = p.start - offset
            hi = p.end - offset
            limit = hi + SECOND
            if n+1 < len(orders):
                limit = min(limit, orders[n+1].start-offset-1)
            best = None
            for i in range(max(0, bisect_left(times, lo)-1), bisect_right(times, limit)):
                censored = i == len(gaps)
                length = end - times[i] if censored else gaps[i]
                if (i in used or length < threshold or times[i] + length < lo
                        or (best and length <= best.length)):
                    continue
                margin = self.normal + uncertainty
                onset = "early" if times[i] < lo-margin else "late" if times[i] > hi+margin else "yes"
                best = Gap(i, length, times[i]-lo, onset, censored)
            self.matches.append(best)
            if best:
                used.add(best.i)
            else:
                j = bisect_right(times, lo)
                if 0 < j < len(times):
                    self.ordinary[n] = f"gap across order start={ms(gaps[j-1])} ms"
        free = (j for j in range(len(gaps)) if j not in used)
        longest = max(free, key=gaps.__getitem__, default=None)
        if longest is not None:
            self.outside = f"{ms(gaps[longest])} after observation {longest+1}"

    def describe(self, n):
        g = self.matches[n]
        if not g:
            return "no distinct pause, " + self.ordinary.get(n, "insufficient coverage")
        length = (">=" if g.censored else "") + ms(g.length)
        return (f"{length} ms after observation {g.i+1}, start {g.offset/MS:+.3f} ms,"
                f" at order={g.onset}" + (" (no return observed)" if g.censored else ""))

    def summary(self):
        lengths = [g.length for g in self.matches if g and not g.censored]
        count = sum(1 for g in self.matches if g and g.censored)
        stats = "n/a"
        if lengths:
            stats = "/".join(ms(v) for v in (min(lengths), median(lengths), max(lengths)))
        print(f"{self.label} ms normal={ms(self.normal)} complete={len(lengths)} bounds={count}"
              f" min/median/max={stats} outside={self.outside or 'n/a'}")


def compare_clocks(caller, guest, normal):
    delta = guest - caller
    tolerance = MS + normal + abs(caller) / 10000
    return (f"guest={ms(guest)} caller={ms(caller)}"
            f" difference={delta/MS:+.3f} ms in step={yes(abs(delta) <= tolerance)}")


def elapsed(c, i, j, normal):
    clocks = compare_clocks(c.times[j]-c.times[i], c.up[j]-c.up[i], normal)
    return f"#{c.numbers[i]}..{c.numbers[j]} {clocks}"


def clock_checks(c, normal):
    if len(c.times) < 2:
        print(f"{c.name} uptime unavailable")
        return
    print(f"{c.name} uptime first to last reply {elapsed(c, 0, -1, normal)}")
    # How late each reply is, against the earliest of the first twenty: by how much more time went by here than in the machine.
    # A reply that was held back on its way is late, and the next ones are on time again. When the machine's own clock jumps
    # forward, every reply after that is early.
    start = min(c.times[i] - c.up[i] for i in range(min(20, len(c.times))))
    late = array("q", (at - up - start for at, up in zip(c.times, c.up)))
    worst = count = index = 0
    for j in range(1, len(c.times)):
        wall = c.times[j] - c.times[j-1]
        step = c.up[j] - c.up[j-1] - wall
        count += abs(step) > MS + normal + abs(wall)/10000
        if abs(step) > abs(worst):
            worst, index = step, j
        # The machine stands still while a second Linux takes over, and its clock goes on. When the reply before that was held
        # back, both arrive together. So the step may be as long as the reply before it was late.
        held = max(0, late[j-1]) if c.name == "listens" else 0
        if step > SECOND + held + c.times[j-1] - c.sent[j-1]:
            c.report.unsure(c.name + " unexplained uptime jump", f"at #{c.numbers[j]}")
    drift = SECOND + (c.times[-1] - c.times[0]) // 10000
    early = next((j for j, by in enumerate(late) if by < -drift), None)
    if early is not None:
        c.report.unsure(c.name + " machine's clock ahead", f"from #{c.numbers[early]} on, by {ms(-late[early])} ms")
    if late[-1] > drift:
        c.report.unsure(c.name + " machine's clock behind at the end", f"by {ms(late[-1])} ms")
    print(f"  adjacent differences outside allowance={count} worst={worst/MS:+.3f} ms"
          f" at #{c.numbers[index]}")


def analyze(folder):
    report = Report()
    print("Run", folder.name)
    read_orders(folder / "panics.txt", report)
    callers = [Caller(name, report) for name in ("asks", "listens")]
    for c in callers:
        c.read(folder / (c.name + ".txt"))
    read_disk(folder / "numbers.txt.gz", callers, report)
    if all(c.times for c in callers) and callers[1].status == "stopped":
        ends = [c.times[-1] for c in callers] + [callers[1].end]
        spread = max(ends) - min(ends)
        print(f"Final numbered replies and listener stop span {ms(spread)} ms")
        if spread > SECOND:
            report.unsure("streams end far apart", f"spread={ms(spread)} ms")
    captures = [Capture(c) for c in callers]
    timings = []
    for cap in captures:
        c = cap.c
        cap.read(folder / (c.name + ".pcap"))
        lines = Timing(c.name + " lines", c.times, c.end, report.orders)
        packets_seen = Timing(c.name + " packets", cap.raw, cap.end, report.orders,
                              cap.offset, cap.error)
        fresh = None
        if len(cap.fresh) != len(cap.raw):
            fresh = Timing(c.name + " new data", cap.fresh, cap.end, report.orders,
                           cap.offset, cap.error)
        timings.append((lines, packets_seen, fresh))
        clock_checks(c, lines.normal)
        if report.orders and c.times:
            tail = c.times[-1] - report.orders[-1].end
            print(f"  last reply minus final order end={ms(tail)} ms")
            if tail < SECOND:
                report.unsure(c.name + " less than one second after last panic")
    if all(c.times for c in callers):
        first = min(callers, key=lambda c: c.times[0])
        last = max(callers, key=lambda c: c.times[-1])
        clocks = compare_clocks(last.times[-1] - first.times[0], last.up[-1] - first.up[0],
                                max(group[0].normal for group in timings))
        print(f"All observed replies, {first.name} #{first.numbers[0]} to"
              f" {last.name} #{last.numbers[-1]} {clocks}")
    print("Gap starts are relative to order start. Packet gaps include repeated data.")
    print("Uptime allowance is one normal spacing plus 1 ms plus 100 ppm.")
    entered = survived = 0
    for n, p in enumerate(report.orders):
        both = all(cap.alive(p) for cap in captures)
        covered = all(cap.through(p) for cap in captures)
        entered += both
        survived += covered
        print(f"Panic {n+1} {p.server} {p.start}..{p.end} ns ({ms(p.end-p.start)} ms)"
              f" both open on entry={yes(both)} both replied across={yes(covered)}")
        if not covered:
            report.unsure(f"panic {n+1} lacks replies across both connections")
        for c, (lines, wire, fresh) in zip(callers, timings):
            print(f"  {c.name} lines {lines.describe(n)}")
            print(f"  {c.name} packets {wire.describe(n)}")
            if fresh:
                print(f"  {c.name} new data {fresh.describe(n)}")
            g = lines.matches[n]
            if not g or not wire.matches[n]:
                report.unsure(f"panic {n+1} {c.name} pause unconfirmed")
            elif g.censored or wire.matches[n].censored:
                report.unsure(f"panic {n+1} {c.name} return time unknown")
            if g and not g.censored:
                j = g.i+1
                print(f"  uptime {elapsed(c, g.i, j, lines.normal)}")
                if j+1 < len(c.times) and abs(c.up[j]-c.up[g.i]-g.length) > lines.normal + MS:
                    print(f"  next interval {elapsed(c, j, j+1, lines.normal)}")
                later = bisect_left(c.times, c.times[j]+SECOND)
                if later < len(c.times) and (n+1 == len(report.orders)
                                             or c.times[later] < report.orders[n+1].start):
                    print(f"  recheck {elapsed(c, g.i, later, lines.normal)}")
            elif not g and c.times and c.times[0] < p.start and c.times[-1] > p.end:
                a = bisect_left(c.times, p.start)-1
                b = bisect_right(c.times, p.end)
                print(f"  uptime around order {elapsed(c, a, b, lines.normal)}")
            else:
                print("  uptime across order unknown")
    for group in timings:
        for timing in group:
            if timing:
                timing.summary()
    print(f"Panics={len(report.orders)} both open on entry={entered} both replied across={survived}")
    report.finish()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit("Usage: python count.py FOLDER")
    analyze(Path(sys.argv[1]))
