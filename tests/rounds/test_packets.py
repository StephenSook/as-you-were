"""The packets of the two connections. Here they are real ones, of Linux's loopback in a network of its own,
where a test may read them. The files that lie are made from these."""
import os
from pathlib import Path
import shutil
import struct

import pytest

import judge
import packets
import record
from conftest import change, form_5

RESULTS = Path(__file__).resolve().parents[2] / "results"
GOOD, GAP = ("PASS", "crash_survived"), ("INCOMPLETE", "missing_every_packet")


def stream(raw):
    return next(row["data"] for row in record.rows(raw / "events.jsonl") if row["step"] == "stream")


def records(raw):
    """Each packet as it lies in the file: when, and its heads."""
    data, at, found = (raw / "packets.pcap").read_bytes(), 24, []
    while at < len(data):
        seconds, rest, kept, length = struct.unpack_from("<4I", data, at)
        found.append([seconds * 10**9 + rest, bytearray(data[at + 16 : at + 16 + kept]), length])
        at += 16 + kept
    return found


def put(raw, found, told=True):
    """With `told` the caller says that there were as many."""
    (raw / "packets.pcap").write_bytes(packets.START + b"".join(
        struct.pack("<4I", *divmod(at, 10**9), len(packet), length) + packet for at, packet, length in found))
    if told:
        def count(rows):
            for row in rows:
                if row["step"] == "stream":
                    row["data"]["packets"]["kept"] = len(found)
        change(raw, "events.jsonl", count)


def pause(raw):
    """The first packet of the caller after the longest silence of the server, and where that began."""
    rows = packets.read(raw / "packets.pcap")
    heard = [row[0] for row in rows if not row[1]]
    _, start = max((b - a, a) for a, b in zip(heard, heard[1:]))
    return next(n for n, row in enumerate(rows) if row[0] == start)


def flagged(raw, flags, sent=False):
    """One more packet in the silence, like the last one of that side, with these flags."""
    found, at = records(raw), pause(raw)
    like = next(p for p, row in zip(found[at::-1], packets.read(raw / "packets.pcap")[at::-1]) if row[1] == sent)
    packet = bytearray(like[1])
    packet[33] = flags
    found.insert(at + 1, [found[at][0] + 10**6, packet, len(packet)])
    put(raw, found)


def again(raw, told):
    """The caller's Linux sends its last question once more in the silence."""
    found, rows, at = records(raw), packets.read(raw / "packets.pcap"), pause(raw)
    last = max(n for n, row in enumerate(rows) if n < at + 3 and row[1] and row[6])
    found.insert(at + 3, [found[at][0] + 5 * 10**8, *found[last][1:]])
    found.sort(key=lambda p: p[0])
    put(raw, found)
    if told:
        def tcp(lines):
            for name in judge.TCP:
                lines[-1][name]["resent"] += 1
        change(raw, "tcp.jsonl", tcp)
        linux(raw, "RetransSegs", resent(raw))


def confirmed(raw, sent, said=0):
    """One more packet in the silence, in which that side confirms more than the other one sent. With `said` it did send
    those bytes, and only TCP does not know of them."""
    found, rows, at = records(raw), packets.read(raw / "packets.pcap"), pause(raw)
    name = judge.TCP[0]
    whole = record.rows(raw / "tcp.jsonl")[-1][name]["received" if sent else "acked"]
    ports = next(row[2] for row in rows if row[1])
    begin = next(row[4] for row in rows if row[2] == ports and row[1] != sent and row[3] & packets.SYN)
    more = []
    for side, field, number in ((not sent, 4, whole), (sent, 8, whole + 10)):
        packet = bytearray(next(p[1] for p, row in zip(found[at::-1], rows[at::-1]) if row[1] == side and row[2] == ports))
        struct.pack_into(">I", packet, 20 + field, begin + 1 + number & 0xFFFFFFFF)
        more.append([found[at][0] + 10**6 * len(more) + 10**6, packet, len(packet) + (said if side != sent else 0)])
    found[at + 1 : at + 1] = more if said else more[1:]
    put(raw, found)


def resent(raw):
    """What TCP says of the two connections alone."""
    first, *_, last = record.rows(raw / "tcp.jsonl")
    return sum(last[name]["resent"] - first[name]["resent"] for name in judge.TCP)


def linux(raw, counter, more):
    """That counter has gone up by so many. What Linux had counted itself is no measure: it has others than these two
    connections in it, and on a busy computer those send again too."""
    def count(rows):
        for row in rows:
            if row["step"] == "stream":
                counted = row["data"]["linux"]
                counted["after"][counter] = counted["before"][counter] + more
    change(raw, "events.jsonl", count)


def opened_again(raw):
    """The same two ends, and the first packet of all once more in the silence."""
    found, at = records(raw), pause(raw)
    found.insert(at + 1, [found[at][0] + 10**6, *found[0][1:]])
    put(raw, found)


def without(raw, which, told=True):
    found, rows = records(raw), packets.read(raw / "packets.pcap")
    chosen = [n for n, row in enumerate(rows) if row[1] and row[6]]
    drop = {"one": [chosen[len(chosen) // 2]], "end": range(pause(raw) + 1, len(rows))}[which]
    put(raw, [p for n, p in enumerate(found) if n not in drop], told)


def lost(raw):
    def count(rows):
        for row in rows:
            if row["step"] == "stream":
                row["data"]["packets"]["lost"] = 3
    change(raw, "events.jsonl", count)


LIES = {
    "as it was": (lambda raw: None, GOOD),
    "no file": (lambda raw: (raw / "packets.pcap").unlink(), GAP),
    "an empty file": (lambda raw: (raw / "packets.pcap").write_bytes(b""), GAP),
    "cut off": (lambda raw: os.truncate(raw / "packets.pcap", 5000), GAP),
    "one packet less than told": (lambda raw: without(raw, "one", told=False), GAP),
    "a hole": (lambda raw: without(raw, "one"), GAP),
    "nothing after the crash": (lambda raw: without(raw, "end"), GAP),
    "sent again, and TCP says no": (lambda raw: again(raw, told=False), GAP),
    "sent again": (lambda raw: again(raw, told=True), GOOD),
    "Linux sent less again than TCP did": (lambda raw: (again(raw, told=True), linux(raw, "RetransSegs", resent(raw) - 1)), GAP),
    "the server confirmed what was not sent": (lambda raw: confirmed(raw, sent=False), GAP),
    "the caller confirmed what was not sent": (lambda raw: confirmed(raw, sent=True), GAP),
    "bytes of the server that TCP did not count": (lambda raw: confirmed(raw, sent=True, said=10), GAP),
    "bytes of the caller that TCP did not count": (lambda raw: confirmed(raw, sent=False, said=10), GAP),
    "counters that went back": (lambda raw: linux(raw, "ActiveOpens", -1), GAP),
    "too fast for the writer": (lost, GOOD),
    "a reset of the server": (lambda raw: flagged(raw, packets.RST), ("FAIL", "connection_reset")),
    "a reset of the caller": (lambda raw: flagged(raw, packets.RST, sent=True), ("FAIL", "connection_reset")),
    "the server closed": (lambda raw: flagged(raw, packets.FIN | packets.ACK), ("FAIL", "connection_closed")),
    "opened once more": (lambda raw: flagged(raw, packets.SYN, sent=True), ("FAIL", "other_connection")),
    "opened with the same number": (opened_again, ("FAIL", "other_connection")),
    "opened by the server": (lambda raw: flagged(raw, packets.SYN | packets.ACK), ("FAIL", "other_connection")),
}


@pytest.mark.parametrize("what", LIES)
def test_what_the_packets_have_to_show(seen, tmp_path, replay, what):
    raw = shutil.copytree(seen["survived"], tmp_path / "raw")
    lie, answer = LIES[what]
    lie(raw)
    assert replay(raw) == answer


@pytest.mark.parametrize("what", [what for what in LIES if "Linux" in what or "counters" in what])
def test_a_lie_about_linux_stays_one_where_others_send_again_too(seen, tmp_path, replay, what):
    raw = shutil.copytree(seen["survived"], tmp_path / "raw")
    linux(raw, "RetransSegs", resent(raw) + 2)
    assert replay(raw) == GOOD
    lie, answer = LIES[what]
    lie(raw)
    assert replay(raw) == answer


def test_the_file_of_another_round(seen, tmp_path, replay):
    raw = shutil.copytree(seen["survived"], tmp_path / "raw")
    shutil.copy(seen["calm"] / "packets.pcap", raw)
    put(raw, [p for p, row in zip(records(raw), packets.read(raw / "packets.pcap")) if not row[3] & packets.FIN])
    assert replay(raw)[0] in ("INCOMPLETE", "FAIL")


def test_what_is_told_of_them(seen, tmp_path, replay):
    calm, survived = (replay(seen[name], all=True) for name in ("calm", "survived"))
    assert calm["verdict"] == survived["verdict"] == "PASS"
    assert calm["packets"]["resent"] == survived["packets"]["resent"] == 0
    crash = survived["packets"]
    assert crash["silent_ms"] > 900 > 500 > calm["packets"]["silent_ms"]
    assert abs(crash["silent_ms"] - survived["silence_ms"]) < 300 and crash["kept"] > calm["packets"]["kept"] > 30
    raw = shutil.copytree(seen["survived"], tmp_path / "raw")
    again(raw, told=True)
    lost(raw)
    told = replay(raw, all=True)["packets"]
    assert told["lost"] == 3 and crash["lost"] == 0
    assert (told["resent"], told["resent_in_silence"], told["kept"]) == (1, 1, crash["kept"] + 1)


def test_the_packets_alone_show_a_plain_crash(seen, replay):
    """The control: the old connections end. Linux says a program's goodbye if it had read all, or resets them."""
    assert replay(seen["plain"])[0] == "FAIL"
    only = judge.report(seen["plain"], checks=(judge.every_packet,))
    assert only["verdict"] == "FAIL" and only["reasons"][0] in ("connection_reset", "connection_closed")


def test_a_real_crash_in_the_packets(replay):
    """Plain virtax on a test server. Whatever the caller's Linux sent again fell into the silence, and nothing came
    of it: then both connections were reset."""
    said = replay(RESULTS / "witness-packets/1-panic", all=True)
    told = {k: said["packets"][k] for k in ("resent", "resent_in_silence", "silent_ms", "lost", "skipped")}
    assert told == dict(resent=12, resent_in_silence=12, silent_ms=6940, lost=0, skipped=0)
    assert said["resent"] == 12 and "connection_reset" in said["reasons"]


def test_without_the_right_there_is_no_file(seen, replay):
    raw = seen["blind"]
    assert not (raw / "packets.pcap").exists() and stream(raw)["packets"] is None
    said = replay(raw, all=True)
    assert said["verdict"] == "PASS" and "packets" not in said


@pytest.mark.parametrize("lost", ["packets", "linux"])
def test_a_round_from_before_the_packets_were_kept(seen, tmp_path, replay, lost):
    """Form 5 had no word for them. One of form 6 has to say what became of them."""
    raw = shutil.copytree(seen["blind"], tmp_path / "raw")

    def drop(rows):
        for row in rows:
            if row["step"] == "stream":
                del row["data"][lost]
    change(raw, "events.jsonl", drop)
    assert replay(raw) == GAP
    form_5(raw)
    assert replay(raw) == ("PASS", "crash_survived")


def test_damaged_packets_are_counted_and_left_out(seen, replay):
    raw = seen["damaged"]
    assert stream(raw)["packets"] == dict(kept=len(records(raw)), lost=0, skipped=4)
    said = replay(raw, all=True)
    assert said["verdict"] == "PASS" and said["packets"]["skipped"] == 4


@pytest.mark.parametrize("name,why", [("broken", "writer"), ("no_card", "no_card")])
def test_a_writer_that_failed_is_no_missing_right(seen, replay, name, why):
    assert stream(seen[name])["packets"] == dict(failed=why)
    assert replay(seen[name]) == GAP


def test_a_file_that_may_be_shown(seen):
    """No address, nothing that was said, and of the two sums only the one that fits what is there. That of TCP
    covers the addresses too, so with it the real ones could be guessed."""
    raw = seen["survived"]
    assert stream(raw)["packets"] == dict(kept=len(records(raw)), lost=0, skipped=0)
    for _, packet, length in records(raw):
        assert {bytes(packet[12:16]), bytes(packet[16:20])} == {packets.CALLER, packets.SERVER}
        assert len(packet) == (packet[0] & 15) * 4 + (packet[32] >> 4) * 4 <= min(length, packets.LONGEST)
        assert packet[(packet[0] & 15) * 4 + 16 :][:2] == bytes(2)
        total = sum(struct.unpack(">10H", packet[:20]))
        assert (total & 0xFFFF) + (total >> 16) == 0xFFFF


def test_the_times_are_those_of_the_events(seen):
    """Each question goes out right after the caller wrote down its time. A crowded computer can hold one of them up in
    between, but a wrong clock moves them all."""
    raw = seen["survived"]
    order = next(row["data"]["asked_ms"] for row in record.rows(raw / "events.jsonl") if row["step"] == "panic")
    asked = [m["t_ms"] for m in record.rows(raw / "caller.jsonl") if m["op"] != "pulse" and m["t_ms"] < order]
    sent = [row[0] / 1e6 for row in packets.read(raw / "packets.pcap") if row[1] and row[6] > 90]
    after = sorted(at - t for at, t in zip(sent[1:], asked))  # With the first one the caller opens the connection.
    assert len(after) > 9 and abs(after[len(after) // 2]) < packets.INEXACT / 1e6, after
