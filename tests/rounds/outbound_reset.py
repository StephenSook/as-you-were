# SPDX-License-Identifier: Apache-2.0
"""What became of a connection that a machine had opened, when the server it was moved away from was restarted. It is read from
the packets of the round, as the outside saw them, and the restarted server's own log is set to their clock.

  outbound_reset.py <folder>              reads every round in it and writes summary.txt there. A round is a folder with the
                                          files in FILES, or such a folder packed: <name>.tar.xz
  outbound_reset.py --check <folder>      ends with 1 if summary.txt says something else
  outbound_reset.py --pack <from> <to>    packs those files of each round into the folder <to>, and writes summary.txt there

These rounds count for no number of ours: away.py played them with changes.patch over it, for a report to virtax's makers."""
import datetime
import json
from pathlib import Path
import re
import statistics
import struct
import sys
import tarfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cluster_sum  # noqa: E402
from cluster_sum import name_of, plain, runs, with_numbers  # noqa: E402

MARK = "capture.pcap"
FILES = MARK, "far.jsonl", "meta.json", "old.jsonl", "steps.jsonl"
# The restarted server's log since its new start. A round without a restart has none.
LOG = "journal-a-home.txt"
PORT = 7700  # Where the outside waits for the machine's connection.
FIN, SYN, RST, ACK = 1, 2, 4, 16


def packets(path):
    """Each packet once: tcpdump saw it at every card of the computer that it went over."""
    data, at, seen = path.read_bytes(), 24, {}
    magic, link = struct.unpack("<I16xI", data[:24])
    if magic != 0xa1b2c3d4 or link != 276:
        raise ValueError(f"{path} is no capture of all cards in microseconds")
    while at < len(data):
        s, us, size = struct.unpack("<III", data[at:at + 12])
        kind, packet, when = data[at + 16:at + 18], data[at + 36:at + 16 + size], s + us / 1e6
        at += 16 + size
        if kind == b"\x08\x06":
            row = dict(what="arp", src=packet[14:18], dst=packet[24:28], asks=packet[7] == 1)
        elif kind == b"\x08\x00" and packet[9] == 6:
            head = (packet[0] & 15) * 4
            sport, dport, seq, ack, offset, flags = struct.unpack(">HHIIBB", packet[head:head + 14])
            begins = head + (offset >> 4) * 4
            row = dict(what="tcp", src=packet[12:16], dst=packet[16:20], sport=sport, dport=dport, seq=seq, ack=ack,
                       flags=flags, ttl=packet[8], size=struct.unpack(">H", packet[2:4])[0] - begins, data=packet[begins:])
        else:
            continue
        same = tuple(row.values())
        if when - seen.get(same, 0) > .001:
            yield dict(row, at=when)
        seen[same] = when


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def after_the_longest(times):
    """When it began again after the longest silence between them."""
    return max(zip(times, times[1:]), key=lambda two: two[1] - two[0])[1]


def waited(told, since):
    """The longest time without another line at the machine, as it told the caller who asked it all the time: in seconds."""
    new = {}
    for row in told:
        if row["ns"] > since:
            new.setdefault(row["answer"]["far"], row["ns"] / 1e9)
    times = list(new.values())
    return max(b - a for a, b in zip(times, times[1:]))


def clock(got, far):
    """What to add to the computer's own seconds for those of the capture: by the numbers that the outside sent and noted."""
    noted = {str(row["sent"]).encode(): row["ns"] / 1e9 for row in reversed(far) if "sent" in row}
    sent = {}
    for p in got:
        if p["what"] == "tcp" and p["sport"] == PORT and (number := p["data"].split(b" ")[0]) in noted:
            sent.setdefault(number, p["at"])
    return statistics.median(at - noted[number] for number, at in sent.items())


def opened(log, asked, last):
    """When the restarted server's worker said that its network is open: at the earliest, in seconds of the capture. After a
    start a server's own clock can be behind. It asks who has the pool's address before it can say that it has a path to it."""
    def when(line):
        return datetime.datetime.fromisoformat(re.search(r"\d{4}-\d\d-\d\dT[\d:.]+", line)[0] + "+00:00").timestamp()
    pool = next(line for line in log if "a path of the pool volume" in line)
    address = bytes(map(int, re.search(r"path=([\d.]+):", pool)[1].split(".")))
    behind = next(at for at, whom in asked if whom == address and at > last) - when(pool)
    return when(next(line for line in log if "the network is open" in line)) + behind


def look(root):
    got, order = list(packets(root / MARK)), next(row for row in rows(root / "steps.jsonl") if row["what"] == "restart")
    began = order["asked"] / 1e9 + clock(got, rows(root / "far.jsonl"))
    told = [row for row in rows(root / "old.jsonl") if "answer" in row]
    said = dict(restarted=not order.get("none"), lines=told[-1]["answer"]["far"], ended=told[-1]["answer"]["far_ended"])
    # The connection that was open at the order. The machine opens another one when it is started again.
    out = [p for p in got if p["what"] == "tcp" and p["dport"] == PORT]
    server, port = next((p["src"], p["sport"]) for p in reversed(out) if p["at"] < began)
    out = [p for p in out if (p["src"], p["sport"]) == (server, port)]
    reset = next((p for p in out if p["flags"] & RST), None)
    spoke = [p["at"] for p in out if not p["flags"] & RST and (reset is None or p["at"] < reset["at"])]
    if reset is None or reset["ttl"] != 64:  # With 63 it is the machine's own, when it was stopped: its server is on the way.
        return dict(said, went_on=spoke[-1] - began, waited=waited(told, order["asked"]), ttl=reset and reset["ttl"])
    last = spoke[-1]
    came = [p for p in got if p["what"] == "tcp" and p["sport"] == PORT and p["dport"] == port and p["at"] < reset["at"]]
    here = [p for p in got if p["src"] == server and last < p["at"] <= reset["at"]]
    again = after_the_longest([last, *(p["at"] for p in here)])
    answers = next(p["at"] for p in here if p["at"] >= again and p["what"] == "tcp" and p["sport"] == 22
                   and p["flags"] & (SYN | ACK) == SYN | ACK)
    # When the machine is stopped it closes its side of the connection.
    stopped = next(p["at"] for p in got if p["what"] == "tcp" and p["dport"] == PORT and p["sport"] == port
                   and p["flags"] & FIN and p["at"] > reset["at"])
    asked = [(p["at"], p["dst"]) for p in got if p["what"] == "arp" and p["src"] == server and p["asks"]]
    log = (root / LOG).read_text(errors="replace").splitlines()
    return dict(said, reset=reset["at"] - last, ttl=reset["ttl"], answers=answers - last, open=opened(log, asked, last) - last,
                after_ms=(reset["at"] - came[-1]["at"]) * 1000, size=came[-1]["size"],
                times=sum((p["seq"], p["size"]) == (came[-1]["seq"], came[-1]["size"]) for p in came),
                quiet=stopped - reset["at"])


def words(found):
    side = f"the machine had {found['lines']} lines, and its side of the connection had " + (
        f"ended: {found['ended']}" if found["ended"] else "not ended")
    if "reset" not in found:
        return [f"the connection WENT ON for {found['went_on']:.0f} s after the order, "
                + ("and the server was restarted" if found["restarted"] else "and no server was restarted")
                + f": the machine never waited longer than {found['waited']:.2f} s for the next line", side]
    return [f"RESET by the restarted server itself (TTL {found['ttl']}), {found['after_ms']:.2f} ms after the outside had sent "
            f"the same {found['size']} bytes {found['times']} times",
            f"seconds after the machine's last packet: the server's address answers at {found['answers']:.2f}, the reset comes "
            f"at {found['reset']:.2f}, its network is open at {found['open']:.2f} at the earliest",
            f"{side} when it was stopped, {found['quiet']:.0f} s after the reset"]


def summary(folder):
    lines = [f"{name_of(folder)}: a connection that a machine had opened, and a restart of the server it was moved away from", ""]
    with runs(folder, MARK) as roots:
        for root in roots:
            meta = json.loads((root / "meta.json").read_text())
            lines += [f"{root.name}, began at {meta['utc']}", *words(look(root)), ""]
    return with_numbers(lines[:-1], [])


def pack(source, target):
    target.mkdir(parents=True, exist_ok=True)
    for root in sorted(path.parent for path in source.glob(f"*/{MARK}")):
        with tarfile.open(target / (root.name + ".tar.xz"), "x:xz") as tar:
            for name in FILES + (LOG,) * look(root)["restarted"]:
                tar.add(root / name, f"{root.name}/{name}", filter=plain)


if __name__ == "__main__":
    raise SystemExit(cluster_sum.main(sys.argv[1:], pack, summary, __doc__))
