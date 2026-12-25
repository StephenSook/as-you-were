# SPDX-License-Identifier: Apache-2.0
"""The two counters, without a server: a good series is HELD by both, and each planted fault is LOST by both.

The good series is a real one: machine.py answers the loop's own caller over this computer's loopback, and packets.py writes the
packets down when the test runs as root. Without that right they are made here from the same lines."""
import gzip
import json
import os
from pathlib import Path
import re
import shutil
import socket
import struct
import subprocess
import sys
import time

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import count  # noqa: E402
import loop  # noqa: E402

PANIC = "[  219.004032] Kernel panic - not syncing: sysrq triggered crash\r\n"


def free_port():
    with socket.create_server(("127.0.0.1", 0)) as s:
        return s.getsockname()[1]


def machine(folder, *more):
    port = free_port()
    child = subprocess.Popen([sys.executable, "-I", "-c", (HERE / "machine.py").read_text(), str(folder / "numbers.txt"), str(port), *more])
    for _ in range(100):
        try:
            socket.create_connection(("127.0.0.1", port), 1).close()
            return child, port
        except OSError:
            time.sleep(0.1)
    raise AssertionError("the machine's program does not listen")


def lines(caller, count):
    end = time.monotonic() + 30
    while caller.own.count < count:
        assert time.monotonic() < end and not caller.ended
        time.sleep(0.01)


def packets(rows):
    """What the caller's Linux would have written of a connection that carried these rows."""
    caller, there = bytes([192, 0, 2, 1]), bytes([192, 0, 2, 2])
    out, at, ours, its = [struct.pack("<IHHiIII", 0xA1B23C4D, 2, 4, 0, 0, 120, 101)], 0, 1000, 2**32 - 500

    def add(ms, sent, flags, sequence, size):
        ends, ports = ((caller, there), (5000, 6000)) if sent else ((there, caller), (6000, 5000))
        packet = struct.pack(">BBHHHBBH", 0x45, 0, 40 + size, 0, 0, 64, 6, 0) + ends[0] + ends[1] + struct.pack(">HHIIBBHHH", *ports, sequence % 2**32, 0, 5 << 4, flags, 0, 0, 0)
        out.append(struct.pack("<4I", ms // 1000, ms % 1000 * 10**6, len(packet), 40 + size) + packet)
    add(at, True, 2, ours, 0)
    add(at, False, 18, its, 0)
    ours, its = ours + 1, its + 1
    for row in rows:
        asked, came, number, line = row.split(" ", 3)
        add(int(asked) // 10**6, True, 24, ours, len(number) + 1)
        add(int(came) // 10**6, False, 24, its, len(line) + 1)
        ours, its = ours + len(number) + 1, its + len(line) + 1
    return b"".join(out)


@pytest.fixture(scope="module")
def real(tmp_path_factory):
    """Some seconds of the real caller and the real program, and one silence as a crash makes it."""
    folder = tmp_path_factory.mktemp("real")
    child, port = machine(folder)
    try:
        caller = loop.Caller(("127.0.0.1", port), folder)
        caller.start()
        lines(caller, 25)
        os.kill(child.pid, 19)
        time.sleep(0.9)
        os.kill(child.pid, 18)
        lines(caller, 50)
        caller.end()
        assert caller.ended is None and caller.own.wrong is None
        assert caller.longest(0, loop.now())[0] > 850
    finally:
        child.kill()
        child.wait()
    if not (folder / "packets.pcap").exists():
        (folder / "packets.pcap").write_bytes(packets((folder / "caller.txt").read_text().splitlines()))
    (folder / "console-A.txt").write_text("a start\r\n" + PANIC + "---[ end Kernel panic - not syncing: sysrq triggered crash ]---\r\n")
    (folder / "console-B.txt").write_text("a start\r\n")
    return folder


@pytest.fixture
def series(real, tmp_path):
    return Path(shutil.copytree(real, tmp_path / "series"))


def both(folder, capsys):
    """What the loop's own count says of it and what the second counter says, each as its code and its words."""
    text, good = loop.again(folder)
    code = count.main(folder)
    return (0 if good else 1, text), (code, capsys.readouterr().out)


def lines_of(folder):
    return (folder / "caller.txt").read_text().splitlines()


def write(folder, rows, own=None):
    """The caller's lines as they are now, and the packets that would have carried them. `own` is the machine's file."""
    (folder / "caller.txt").write_text("".join(row + "\n" for row in rows))
    (folder / "packets.pcap").write_bytes(packets(rows))
    if own is not None:
        (folder / "numbers.txt").write_text("".join(row + "\n" for row in own))


def changed(row, place, to):
    words = row.split(" ")
    words[3 + place] = to
    return " ".join(words)


def test_a_good_series_is_held_by_both(series, capsys):
    (own, text), (second, said) = both(series, capsys)
    assert (own, second) == (0, 0), said
    assert text.startswith("HELD: ") and said.endswith("HELD\n")
    assert "The servers panicked 1 times: A 1, B 0." in said and "Silences of more than 600 ms: 1," in said


def test_the_packets_of_the_good_series_are_made_as_they_are_read(series, capsys):
    write(series, lines_of(series))
    assert both(series, capsys)[1][0] == 0


def test_an_answer_that_never_came(series, capsys):
    rows = lines_of(series)
    write(series, rows[:20] + rows[21:])
    (own, text), (second, said) = both(series, capsys)
    assert own == second == 1
    assert "a line is missing" in text and "a line came twice, or one is missing" in said and "lines in the machine's file never came, 1 times: 1" in said


def test_an_answer_that_came_twice(series, capsys):
    rows = lines_of(series)
    write(series, rows[:21] + rows[20:])
    (own, text), (second, said) = both(series, capsys)
    assert own == second == 1
    assert "a line came twice" in text and "a line came twice, or one is missing" in said and "lines came that are not in the machine's file" in said


def test_an_answer_for_another_number(series, capsys):
    rows = lines_of(series)
    rows[20] = changed(rows[20], 1, "20")
    write(series, rows)
    (own, text), (second, said) = both(series, capsys)
    assert own == second == 1
    assert "the line for 20 came as the one for 21" in text and "a line is for another number" in said and "the machine wrote another line than came" in said


def test_a_wrong_page(series, capsys):
    rows, own = lines_of(series), (series / "numbers.txt").read_text().splitlines()
    for at in range(30, len(rows)):
        rows[at], own[at + 1] = changed(rows[at], 6, "1"), own[at + 1][:-1] + "1"
    write(series, rows, own)
    (first, text), (second, said) = both(series, capsys)
    assert first == second == 1
    assert "1 pages of the machine's memory were wrong when it answered 31" in text and "the machine found wrong pages in its memory" in said
    assert len(re.findall(", [0-9]+ times: ", said)) == 1, said


@pytest.mark.parametrize("place, to, one, other", [(2, "00000000-1111-2222-3333-444444444444", "another start answers 31", "not one start of the machine answered"),
                                                   (3, "0123456789abcdef", "another start answers 31", "not one start of its program answered")])
def test_a_second_start(series, capsys, place, to, one, other):
    """Also when that start went on with the count, so that no number is missing."""
    rows, own = lines_of(series), (series / "numbers.txt").read_text().splitlines()
    for at in range(30, len(rows)):
        rows[at] = changed(rows[at], place, to)
        own[at + 1] = rows[at].split(" ", 3)[3]
    words = own[0].split(" ")
    words[place - 1] = to
    write(series, rows, own[:31] + [" ".join(words)] + own[31:])
    (first, text), (second, said) = both(series, capsys)
    assert first == second == 1
    assert one in text and other in said and "the machine's file has not one start" in said


def test_a_connection_that_was_opened_again(series, capsys):
    """The lines alone would not show this: only the packets do."""
    data = (series / "packets.pcap").read_bytes()
    rows = lines_of(series)
    again = packets(rows[40:])[24:].replace(struct.pack(">HH", 5000, 6000), struct.pack(">HH", 5001, 6000)).replace(struct.pack(">HH", 6000, 5000), struct.pack(">HH", 6000, 5001))
    (series / "packets.pcap").write_bytes(data + again)
    second, said = both(series, capsys)[1]
    assert second == 1 and "the packets show not one connection" in said


@pytest.mark.parametrize("flags, words", [(4, "a packet broke the connection off"), (17, "a packet ended the connection")])
def test_a_connection_that_ended(series, capsys, flags, words):
    rows = lines_of(series)
    asked, came, number, _ = rows[-1].split(" ", 3)
    write(series, rows[:-1] + [f"{asked} {came} {number} ConnectionResetError: [Errno 104] Connection reset by peer"])
    data = bytearray(packets(rows[:-1]))
    last = len(data) - 40
    data[last + 33] = flags
    (series / "packets.pcap").write_bytes(data)
    (own, text), (second, said) = both(series, capsys)
    assert own == second == 1
    assert "no line of the machine came" in text and "the caller got no line for its number" in said and words in said


def test_a_crash_that_the_silences_do_not_show(series, capsys):
    with (series / "console-B.txt").open("a") as file:
        file.write(PANIC)
    second, said = both(series, capsys)[1]
    assert second == 1 and "not as many long silences as panics, 1 times: 1 and 2" in said


@pytest.mark.parametrize("name", ["packets.pcap", "numbers.txt", "console-A.txt"])
def test_a_missing_file_is_no_count(series, capsys, name):
    (series / name).unlink()
    if name.startswith("console"):
        (series / "console-B.txt").unlink()
    assert both(series, capsys)[1][0] == 2


def test_a_packed_file_is_read_as_well(series, capsys):
    with gzip.open(series / "numbers.txt.gz", "wb") as file:
        file.write((series / "numbers.txt").read_bytes())
    (series / "numbers.txt").unlink()
    assert both(series, capsys)[1][0] == 0


def test_the_machine_finds_a_byte_that_changed(tmp_path):
    child, port = machine(tmp_path, "plant")
    try:
        caller = loop.Caller(("127.0.0.1", port), tmp_path)
        caller.start()
        end = time.monotonic() + 40
        while not caller.own.wrong and time.monotonic() < end:
            time.sleep(0.1)
        assert caller.own.looks == 2 and "1 pages of the machine's memory were wrong" in caller.own.wrong
        caller.end()
    finally:
        child.kill()
        child.wait()


def test_a_line_is_on_the_disk_before_it_is_sent():
    text = (HERE / "machine.py").read_text()
    assert text.index("os.write(file, line)") < text.index("os.fdatasync(file)") < text.index("connection.sendall(line)")


def test_a_line_that_does_not_come_is_written_down(tmp_path):
    """The loop ends while a number still waits for its line, as after a crash that took the connection."""
    child, port = machine(tmp_path)
    try:
        caller = loop.Caller(("127.0.0.1", port), tmp_path)
        caller.start()
        lines(caller, 5)
        os.kill(child.pid, 19)
        time.sleep(0.3)
        caller.end()
        assert not caller.is_alive()
        assert lines_of(tmp_path)[-1].endswith("ConnectionError: no line came until the end")
        assert loop.again(tmp_path)[1] is False
    finally:
        os.kill(child.pid, 18)
        child.kill()
        child.wait()


def test_the_seed_says_the_same_each_time():
    drawn = loop.plan(7, 100)
    assert drawn == loop.plan(7, 100) != loop.plan(8, 100)
    assert loop.plan(7, 5) == drawn[:5]
    assert {processor for _, processor in drawn} == {0, 1} and all(90 <= pause <= 110 for pause, _ in drawn)


def test_the_time_of_day_is_the_next_one():
    at = loop.when("05:40")
    assert 0 < at - time.time() <= 86400 and time.strftime("%H:%M", time.gmtime(at)) == "05:40"


def test_what_is_read_of_a_server_is_what_it_says(monkeypatch):
    said = "\n".join([loop.YES, loop.NONE, "0", "4c5615c3-2a84-457d-a6dc-5d35cbcca6c9", "Mem:            1768         877         700           1         300         891", "7040 926"])
    monkeypatch.setattr(loop, "on", lambda *_: said + "\n")
    one = object.__new__(loop.Loop).status("61")
    assert one == dict(lines=[loop.YES, loop.NONE], code=0, memory=[1768, 877, 700, 1, 300, 891], drives=[7040, 926])
    assert json.dumps(one)
