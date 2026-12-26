"""Count the evidence from one directory per crash.

WENT ON needs the same guest boot, both original TCP flows through service,
ordered and matching answers, consistent disk readings and clocks in step.
BEGAN ANEW needs a new guest boot on a later reply and on inspection.
NOT KNOWN means that neither claim has enough consistent evidence.
See RULES.md for the cut points and the timing allowance.
"""

import argparse
import json
import struct
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
from itertools import pairwise
from pathlib import Path
from socket import inet_ntoa

MS = 1_000_000  # nanoseconds
BLOCK = 4096
FIN, SYN, RST, ACK = 1, 2, 4, 16
SOCKETS = ("from_caller", "from_guest")


def records(folder, name):
    with (folder / (name + ".jsonl")).open(encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def gap(times):
    """Return duration and both endpoints in the input units."""
    return max(((b - a, a, b) for a, b in pairwise(times)), default=None)


def describe(span, unit=1):
    if span is None:
        return "n/a"
    duration, a, b = span
    if unit == MS:
        return f"{duration / MS:.3f} ({a / MS:.3f} to {b / MS:.3f})"
    return f"{duration} ({a} to {b})"


def first_few(values):
    values = list(values)
    return ",".join(map(str, values[:5])) + ("..." if len(values) > 5 else "") or "-"


@dataclass(frozen=True)
class Packet:
    ns: int
    src: tuple
    dst: tuple
    seq: int
    ack: int
    flags: int
    size: int


def packets(path):
    """Read classic pcap, raw IPv4/TCP. Payloads can be entirely cut off."""
    formats = {
        bytes.fromhex("4d3cb2a1"): ("<", 1),
        bytes.fromhex("a1b23c4d"): (">", 1),
        bytes.fromhex("d4c3b2a1"): ("<", 1000),
        bytes.fromhex("a1b2c3d4"): (">", 1000),
    }
    with path.open("rb") as f:
        head = f.read(24)
        if len(head) != 24 or head[:4] not in formats:
            raise ValueError("missing or invalid pcap header")
        endian, scale = formats[head[:4]]
        major, minor, _, _, snap, link = struct.unpack(endian + "HHIIII", head[4:])
        if (major, minor, link) != (2, 4, 101):
            raise ValueError("expected pcap 2.4 with raw IP")
        while header := f.read(16):
            if len(header) != 16:
                raise ValueError("short pcap record header")
            sec, sub, cap, wire = struct.unpack(endian + "IIII", header)
            if not 40 <= cap <= min(snap, wire, 65535) or sub * scale >= 10**9:
                raise ValueError("bad capture lengths or timestamp")
            b = f.read(cap)
            if len(b) != cap or b[0] >> 4 != 4 or b[9] != 6:
                raise ValueError("short packet or unexpected protocol")
            ip = 4 * (b[0] & 15)
            total = int.from_bytes(b[2:4])
            if ip < 20 or ip + 20 > cap or int.from_bytes(b[6:8]) & 0x3FFF:
                raise ValueError("short or fragmented IPv4 packet")
            tcp = 4 * (b[ip + 12] >> 4)
            if tcp < 20 or ip + tcp > cap or total != wire:
                raise ValueError("bad TCP header or inconsistent wire length")
            sp, dp, seq, ack = struct.unpack_from("!HHII", b, ip)
            yield Packet(sec * 10**9 + sub * scale,
                         (inet_ntoa(b[12:16]), sp), (inet_ntoa(b[16:20]), dp),
                         seq, ack, b[ip + 13], total - ip - tcp)


@dataclass
class Coverage:
    holes: int
    overlap: int
    content: int


def coverage(sent, reverse):
    # Each recording is far shorter than one turn of the sequence space.
    # Anchor on the SYN. Packets out of order can fill an apparent hole.
    start = sent[0].seq
    spans = []
    for p in sent:
        size = p.size + bool(p.flags & SYN) + bool(p.flags & FIN)
        if size:
            left = (p.seq - start) % 2**32
            spans.append((left, left + size))
    edge = holes = overlap = 0
    for left, right in sorted(spans):
        holes += max(0, left - edge)
        overlap += max(0, min(edge, right) - left)
        edge = max(edge, right)
    # An ACK can also expose missing bytes at the end of a capture.
    acked = max(((p.ack - start) % 2**32 for p in reverse
                 if p.flags & ACK and not p.flags & RST), default=0)
    holes += max(0, acked - edge)
    return Coverage(holes, overlap, sum(p.size for p in sent) - overlap)


@dataclass
class Check:
    label: str
    detail: str
    ok: bool


def socket_check(samples, wire_bytes):
    problems = []
    if not samples:
        return ["no TCP samples"], "no samples"
    ids = {x["socket"] for x in samples}
    ends = {x["ends"] for x in samples if x["state"] == 1}
    states = [x["state"] for i, x in enumerate(samples)
              if not i or x["state"] != samples[i - 1]["state"]]
    if len(ids) != 1 or None in ids or len(ends) != 1 or None in ends:
        problems.append("socket or endpoints changed")
    if states != [1]:
        problems.append("left ESTABLISHED")
    for field in ("acked", "sent", "read", "received", "resent"):
        if any(a[field] > b[field] for a, b in pairwise(samples)):
            problems.append(f"{field} fell")
    last = samples[-1]
    if last["received"] > wire_bytes:
        problems.append("kernel received more than capture covers")
    unread = last["received"] - samples[0]["received"] - (last["read"] - samples[0]["read"])
    return problems, (f"Socket {first_few(sorted(map(str, ids)))}, "
                      f"{len(ends)} established endpoint pair(s), states {first_few(states)}, "
                      f"received {last['received']}, read {last['read']}, "
                      f"unread since open {unread}, resent {last['resent']}")


def connection(flow, caller_ip, samples, asked, after, finished):
    if not flow:
        return Check("?", "missing opening flow", False)
    up = [p for p in flow if p.src[0] == caller_ip]
    down = [p for p in flow if p.src[0] != caller_ip]
    if not up or not down:
        return Check("?", "only one direction", False)
    problems = []
    sending = coverage(up, down)
    receiving = coverage(down, up)
    errors, kernel = socket_check(samples, receiving.content)
    problems.extend(errors)
    syns = [p for p in flow if p.flags & SYN]
    fins = [p for p in flow if p.flags & FIN]
    resets = [p for p in flow if p.flags & RST]
    if (len(syns) != 2 or syns[:2] != flow[:2] or syns[0].flags & ACK
            or not syns[1].flags & ACK or syns[0].src != syns[1].dst
            or syns[1].ack != (syns[0].seq + 1) % 2**32
            or len(flow) < 3 or not flow[2].flags & ACK
            or flow[2].ack != (syns[1].seq + 1) % 2**32):
        problems.append("bad handshake or new SYN")
    if sending.holes or receiving.holes:
        problems.append("sequence gap")
    before = sum(p.size > 0 and p.ns < asked * MS for p in down)
    later = sum(p.size > 0 and p.ns > after * MS for p in down)
    inbound = sorted(p.ns for p in down if p.size)
    if not before:
        problems.append("no early data")
    if not later:
        problems.append("no data after fresh reply")
    if resets:
        problems.append("reset")
    if fins and (not finished or len(fins) != 2 or fins[0].src == fins[1].src
                 or any(p.size for p in flow[flow.index(fins[0]) + 1:])):
        problems.append("early or incomplete close")
    label = "RST" if resets else ("break" if problems else ("on/FIN" if fins else "on"))

    def times(group):
        return first_few(f"{p.ns / MS:.3f}" for p in group)

    detail = (f"{up[0].src[1]} to {up[0].dst[1]}, {len(flow)} packets, "
              f"SYN {len(syns)}, RST {len(resets)} at {times(resets)}, "
              f"FIN {len(fins)} at {times(fins)}, "
              f"holes {sending.holes}/{receiving.holes} B, "
              f"overlap {sending.overlap}/{receiving.overlap} B, "
              f"inbound data {before} before, {later} late, max gap {describe(gap(inbound), MS)}. "
              f"{kernel}.")
    if problems:
        detail += " " + ", ".join(problems) + "."
    if receiving.overlap:
        detail += " Repeated sequence bytes do not establish an extra answer."
    return Check(label, detail, not problems)


def network(path, stats, tcp, asked, after, finished):
    data = list(packets(path))
    opens = [p for p in data if p.flags & SYN and not p.flags & ACK]
    if not opens:
        raise ValueError("no TCP open")
    caller, guest = opens[0].src[0], opens[0].dst[0]
    groups = defaultdict(list)
    for p in data:
        pair = (p.src, p.dst) if p.src[0] == caller else (p.dst, p.src)
        groups[pair].append(p)

    original = []
    checks = []
    for ip, name in zip((caller, guest), SOCKETS):
        flow = next((g for g in groups.values() if g[0].src[0] == ip
                     and g[0].flags & SYN and not g[0].flags & ACK), [])
        original.extend(flow)
        checks.append(connection(flow, caller, [x[name] for x in tcp], asked, after, finished))
    errors = []
    if (stats.get("kept") != len(data) or stats.get("lost") != 0
            or stats.get("skipped") != 0):
        errors.append("capture count or loss")
    reversals = [a.ns - b.ns for a, b in pairwise(data) if a.ns > b.ns]
    if any(a.ns > b.ns for flow in groups.values() for a, b in pairwise(flow)):
        errors.append("packet time reversed within a connection")
    if len(groups) != 2:
        errors.append("extra or missing flow")
    if any(r[SOCKETS[0]]["socket"] == r[SOCKETS[1]]["socket"] for r in tcp):
        errors.append("same socket for both flows")
    inbound = sorted(p.ns for p in original if p.src[0] == guest and p.size)
    all_in = sorted(p.ns for p in data if p.src[0] == guest and p.size)
    span = gap(inbound)
    end = next((p.ns for p in data if p.flags & RST), data[-1].ns)
    note = (f"{caller} to {guest}, {len(groups)} flows, {len(data)}/{stats.get('kept')} packets, "
            f"lost {stats.get('lost')}, skipped {stats.get('skipped')}. "
            f"Guest data gap {describe(span, MS)}.")
    if inbound != all_in:
        note += f" All flows {describe(gap(all_in), MS)}."
    if reversals:
        note += f" {len(reversals)} timestamp reversals, largest {max(reversals)} ns."
    if inbound and inbound[-1] <= after * MS and end >= inbound[-1]:
        note += (f" No later content for at least {(end - inbound[-1]) / MS:.3f} ms "
                 "to first reset or capture end.")
    if errors:
        note += " " + ", ".join(errors) + "."
    return checks, Check(f"{span[0] / MS:.3f}" if span else "-", note, not errors and bool(span))


def boot_check(opening, guest, fresh, inspection, asked, seen):
    start = opening.get("boot")
    new = fresh.get("boot")
    final = inspection.get("boot")
    at = fresh.get("answered_ms", -1)
    before = [x for x in guest if x["t_ms"] < asked]
    after = [x for x in guest if x["t_ms"] > seen]
    late = [x for x in after if x["t_ms"] > at]
    label = "unknown"
    if (start and before and all(x["boot"] == start for x in before)
            and at > seen and new and new == final):
        if new == start and all(x["boot"] == start for x in guest):
            label = "same"
        elif new != start and all(
            x["boot"] == (start if x["t_ms"] <= at else new) for x in guest
        ):
            label = "new"
    ids = list(dict.fromkeys(str(x["boot"])[:8] for x in guest))
    detail = (f"Open {str(start)[:8]}, reply IDs {first_few(ids)}, {len(before)} before request, "
              f"{len(after)} after observation, {len(late)} after fresh reply. "
              f"Fresh {str(new)[:8]} at {at}, word_ok {fresh.get('word_ok')}, "
              f"inspection {str(final)[:8]}.")
    if guest and not late and at > guest[-1]["t_ms"]:
        detail += f" Last original answer to fresh reply {at - guest[-1]['t_ms']} ms."
    if label == "unknown":
        detail += " Missing or conflicting boot evidence."
    return Check(label, detail, label == "same")


def exchanges(caller, guest, tcp, session, completed):
    expected = [x["count"] for x in caller]
    got = [x["count"] for x in guest]
    requests = {x["count"]: x for x in caller}
    missing = Counter(expected) - Counter(got)
    duplicates = [n for n, times in Counter(got).items() if times > 1]
    extra = Counter(got) - Counter(expected)
    bad = []
    valid = set()
    for x in guest:
        n = x["count"]
        req = requests.get(n)
        if (req and req["op"] == x["op"] and req["t_ms"] <= x["t_ms"]
                and req["expected_proof"] == x["proof"] and x["proof"]
                and x["proof_ok"] is True and x["word_ok"] is True):
            valid.add(n)
        else:
            bad.append(n)

    issues = []
    if expected != list(range(1, len(caller) + 1)) or not expected:
        issues.append("bad request counts")
    if not session or any(r["session"] != session for r in caller):
        issues.append("session changed")
    if any(r["sender"] != ("guest" if r["op"] == "pulse" else "caller") for r in caller):
        issues.append("wrong sender")
    if missing:
        issues.append("missing " + first_few(missing.elements()))
    if duplicates:
        issues.append("duplicate " + first_few(duplicates))
    if extra:
        issues.append("extra " + first_few(extra.elements()))
    if any(b < a for a, b in pairwise(got)):
        issues.append("out of order")
    if bad:
        issues.append("bad answer " + first_few(bad))
    for name, log in (("request", caller), ("reply", guest), ("TCP", tcp)):
        if any(b["t_ms"] < a["t_ms"] for a, b in pairwise(log)):
            issues.append(name + " time reversed")

    # Terminal samples can repeat a count. They are observations, not replies.
    counts = [x["count"] for i, x in enumerate(tcp)
              if not i or tcp[i - 1]["count"] != x["count"]]
    finish = bool(guest and guest[-1]["op"] == "finish")
    if (not counts or counts != [0] + got[:len(got) - int(finish)]
            or any(b[k]["read"] <= a[k]["read"] for a, b in pairwise(tcp)
                   if b["count"] > a["count"] for k in SOCKETS)):
        issues.append("TCP reads disagree")
    if len(got) != completed:
        issues.append("inspection count differs")
    work = [x["count"] for x in caller if x["op"] == "work"]
    by_caller = [x["count"] for x in caller if x["sender"] == "caller"]
    missing_ops = [requests[n]["op"] for n in missing]
    ordered = all(b > a for a, b in pairwise(got))
    detail = (f"Matched {len(valid)}/{len(expected)}, guest rows {len(got)}, "
              f"caller-initiated {len(valid.intersection(by_caller))}/{len(by_caller)}, "
              f"work {len(valid.intersection(work))}/{len(work)}, ordered {ordered}, "
              f"missing {missing.total()} ({first_few(missing_ops)}), "
              f"duplicates {len(got) - len(set(got))}, bad {len(bad)}, "
              f"TCP last {counts[-1] if counts else '-'} in {len(tcp)} samples, "
              f"inspection count {completed}.")
    if issues:
        detail += " " + ", ".join(issues) + "."
    return Check(f"{len(valid)}/{len(expected)}" + ("!" if issues else ""), detail, not issues)


def disk_check(opening, guest, inspection, completed):
    errors = []
    disk = opening.get("disk")
    if (not disk or inspection.get("disk") != disk
            or any(x["disk"] != disk for x in guest)):
        errors.append("disk ID changed")
    kept = inspection.get("devices", {}).get("kept")
    size = kept[0] if kept else None
    if (not completed or len(guest) != completed
            or any(x["count"] != i for i, x in enumerate(guest, 1))):
        errors.append("missing, repeated or misplaced disk row")
    if size != BLOCK * completed:
        errors.append("final length differs")
    # found describes the file *before* this append. Only compare like prefixes.
    readings = {0: sha256(b"").hexdigest()}
    checked = 0
    for x in guest:
        n = x["count"]
        if not x["chain"] or x["chain"] != x["reverse"]:
            errors.append(f"chain mismatch at {n}")
        found = x.get("found")
        if not found or found[0] != (n - 1) * BLOCK or not found[1]:
            errors.append(f"wrong prefix at {n}")
        else:
            if found[0] in readings and readings[found[0]] != found[1]:
                errors.append(f"prefix digest mismatch at {n}")
            readings[found[0]] = found[1]
        if "devices" in x:
            after = x["devices"].get("kept")
            if not after or after[0] != n * BLOCK or not after[1]:
                errors.append(f"wrong readback at {n}")
            else:
                readings[after[0]] = after[1]
                checked += 1
    if kept:
        if not kept[1] or (size in readings and readings[size] != kept[1]):
            errors.append("inspection digest mismatch")
        readings[size] = kept[1]
    if len(set(readings.values())) != len(readings):
        errors.append("repeated digest at different lengths")
    blocks = "-" if size is None else f"{size / BLOCK:g}"
    detail = (f"{len(guest)} rows, final {size} of {completed * BLOCK} expected bytes, "
              f"{checked} intermediate after-readings. ")
    if errors:
        detail += first_few(errors) + "."
    else:
        detail += "Sizes and available digest pairs agree. Individual contents unproved."
    return Check(f"{blocks}/{completed}" + ("!" if errors else ""), detail, not errors)


def clock_delta(a, b):
    elapsed = b["t_ms"] - a["t_ms"]
    advance = (b["clock"] - a["clock"]) / MS
    diff = advance - elapsed
    text = (f"#{a['count']} to #{b['count']} guest {advance:.3f} vs caller {elapsed} "
            f"({diff:+.3f})")
    return text, diff, advance > 0 and abs(diff) <= 50 + elapsed * .01


def clock_check(caller, guest, asked, seen, same_boot):
    before = [x for x in guest if x["t_ms"] < asked]
    after = [x for x in guest if x["t_ms"] > seen]
    back = [b["count"] for a, b in pairwise(guest) if b["clock"] <= a["clock"]]
    issues = []
    lines = []
    if back:
        issues.append("clock failed to advance at " + first_few(back))
    if len(guest) >= 2:
        note, _, ok = clock_delta(guest[0], guest[-1])
        lines.append(f"Recorded span {note}.")
        if not ok:
            issues.append("span outside tolerance")
    if before and after:
        note, _, ok = clock_delta(before[-1], after[0])
        lines.append(f"Panic markers {note}.")
        if not ok:
            issues.append("marker pair outside tolerance")
    if not same_boot or not before or not after:
        lines.append("No same-boot recovery pair.")
        return Check("?", " ".join(lines + issues), False)

    # A guest pulse can be delivered long after it was written. Keep the
    # immediate reading and also test the next caller-initiated exchange.
    a, b = max(((x, y) for x, y in pairwise(guest) if y["t_ms"] > seen),
               key=lambda pair: pair[1]["t_ms"] - pair[0]["t_ms"])
    note, _, raw_ok = clock_delta(a, b)
    lines.append(f"Longest gap after observation ends on {b['op']}. Raw {note}.")
    requests = {x["count"]: x for x in caller if x["sender"] == "caller"}
    later = next((x for x in guest if x["count"] in requests and x["count"] > b["count"]
                  and requests[x["count"]]["t_ms"] >= b["t_ms"]), None)
    if not later:
        return Check("?", " ".join(lines + issues + ["No follow-up pair."]), False)
    note, diff, ok = clock_delta(a, later)
    lines.append(f"Through next request {note}.")
    if not ok:
        issues.append("recovery outside tolerance")
    elif not raw_ok:
        lines.append("The first reading lags. The next agrees. Delivery delay can explain this.")
    if issues:
        lines.append(", ".join(issues) + ".")
    return Check("off" if issues else f"{diff:+.3f}", " ".join(lines), not issues)


@dataclass
class Result:
    name: str
    boot: Check
    flows: list
    packet_gap: Check
    answer_gap: str
    answers: Check
    disk: Check
    clock: Check
    verdict: str
    reason: str
    notes: list

    def row(self):
        cells = [self.name, self.boot.label, *(f.label for f in self.flows),
                 self.packet_gap.label, self.answer_gap, self.answers.label,
                 self.disk.label, self.clock.label, self.verdict]
        return "| " + " | ".join(cells) + " |"

    def details(self):
        return "\n".join([
            f"{self.name}  {self.verdict}. {self.reason}",
            *self.notes,
            f"Boot. {self.boot.detail}",
            f"A. {self.flows[0].detail}",
            f"B. {self.flows[1].detail}",
            self.packet_gap.detail,
            f"Answers. {self.answers.detail}",
            f"Disk. {self.disk.detail}",
            f"Clock. {self.clock.detail}",
        ])


def analyze(folder):
    folder = Path(folder)
    caller, guest, tcp, events = (records(folder, f) for f in ("caller", "guest", "tcp", "events"))
    event = {r["step"]: r for r in events}

    def info(step):
        return event.get(step, {}).get("data", {})

    panic = info("panic")
    asked, seen = panic.get("asked_ms", -1), panic.get("seen_ms", -1)
    witnessed = (0 <= asked <= seen and panic.get("hits", 0) > 0
                 and sum(r["step"] == "panic" for r in events) == 1)
    opening, fresh, inspection = info("open"), info("new_connection"), info("inspection")
    completed = event.get("inspection", {}).get("count") or 0
    boot = boot_check(opening, guest, fresh, inspection, asked, seen)
    answers = exchanges(caller, guest, tcp, opening.get("session"), completed)
    disk = disk_check(opening, guest, inspection, completed)
    clock = clock_check(caller, guest, asked, seen, boot.ok)
    finished = bool(guest and guest[-1]["op"] == "finish")
    try:
        flows, wire = network(folder / "packets.pcap", info("stream").get("packets", {}),
                              tcp, asked, max(seen, fresh.get("answered_ms", -1)), finished)
    except (OSError, ValueError) as error:
        wire = Check("-", f"Cannot measure capture. {error}", False)
        flows = [Check("?", "Capture unavailable.", False)] * 2

    reply_gap = gap(r["t_ms"] for r in guest)
    initiated = {r["count"] for r in caller if r["sender"] == "caller"}
    caller_gap = gap(r["t_ms"] for r in guest if r["count"] in initiated)
    work_gap = gap(r["t_ms"] for r in guest if r["op"] == "work")
    kernel = info("kernel_changed")
    notes = [
        (f"Panic requested {asked}, observed {seen}. Host boot "
         f"{str(kernel.get('before'))[:8]} to {str(kernel.get('after'))[:8]}."),
        (f"Answer gap {describe(reply_gap)}, caller-initiated {describe(caller_gap)}, "
         f"work only {describe(work_gap)}."),
    ]
    if "unfinished" in event:
        n = info("unfinished").get("count")
        notes.append(f"Count {n} was unfinished. Bytes on one socket do not prove a full answer.")
    if reply_gap and reply_gap[2] < asked:
        notes.append("The longest bounded reply gap was before the panic request.")
    issues = [name for name, passed in (
        ("panic evidence", witnessed), ("guest boot", boot.ok),
        ("flow A", flows[0].ok), ("flow B", flows[1].ok),
        ("capture", wire.ok), ("answers", answers.ok), ("disk", disk.ok), ("clock", clock.ok)
    ) if not passed]
    if witnessed and boot.label == "new":
        verdict = "BEGAN ANEW"
        reason = "Fresh reply and inspection agree on a different boot."
        if disk.ok:
            notes.append("The boot changed but the measured file length survived.")
        if guest and seen < guest[-1]["t_ms"] < fresh["answered_ms"]:
            notes.append("Old replies continued briefly after the panic marker, then stopped.")
    elif issues:
        verdict = "NOT KNOWN"
        reason = "Failed or missing checks for " + ", ".join(issues) + "."
    else:
        verdict = "WENT ON"
        reason = "Same boot and both streams continued. The recorded checks agree."
    return Result(folder.name, boot, flows, wire, str(reply_gap[0]) if reply_gap else "-",
                  answers, disk, clock, verdict, reason, notes)


HEADER = """| Round | Boot | A | B | Data ms | Reply ms | Matched | Blocks | Clock ms | Verdict |
|---|---|---|---|---:|---:|---:|---:|---:|---|"""

KEY = """Times and gaps are in ms. Boot IDs show eight characters. Comparisons use full IDs.
A opened from the caller and B from the guest. Ports and byte pairs run caller to guest first.
on/FIN means the connection lasted through service and then closed. RST means reset.
Data pools both original flows. Reply includes all numbered rows, even guest pulses.
Caller rows give expected proofs. Guest rows give the matching proof and answer time.
TCP read counts check completions up to finish. The last inspection supplies the final count.
Gaps need two observations. They exclude the open-ended silence after the last one.
Matched counts distinct valid answers over expected rows. Blocks are final over expected (4096 B each).
The headers give lengths but contain no payloads. The final file bytes are unavailable.
! marks a failed check. Clock is guest minus caller through the first follow-up request.
? means a comparison is missing. A stable offset does not prove uninterrupted execution."""


RESULTS = Path(__file__).resolve().parents[2] / "results"
# The order of r1 to r8 in RULES.md.
ROUNDS = (
    RESULTS / "rented-controls-2/d-makers-1",
    RESULTS / "rented-2/b-1",
    RESULTS / "rented-controls-2/d-no-disk",
    RESULTS / "rented-2/b-3",
    RESULTS / "rented-controls-2/d-makers-2",
    RESULTS / "rented-2/b-2",
    RESULTS / "rented-controls-2/d-makers-3",
    RESULTS / "rented-controls-2/d-no-capture",
)


def rented(folder):
    panic, = (folder / "judged").glob("*-panic")
    result = analyze(panic)
    result.name = folder.name
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", type=Path, nargs="*", help="raw round folders (default: the eight rented rounds from series 2)")
    parser.add_argument("--table", action="store_true", help="print only the summary")
    args = parser.parse_args()
    results = [analyze(p) for p in args.folders] or [rented(p) for p in ROUNDS]
    print(HEADER)
    for result in results:
        print(result.row())
    if not args.table:
        print()
        print(KEY)
        for result in results:
            print()
            print(result.details())
    return int(any(result.verdict == "NOT KNOWN" for result in results))


if __name__ == "__main__":
    sys.exit(main())
