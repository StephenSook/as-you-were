# SPDX-License-Identifier: Apache-2.0
"""The two counters, without a server: a good series is HELD by both, and each planted fault is LOST by both.

The good series is a real one: machine.py answers the loop's own two callers over this computer's loopback, and packets.py writes
the packets down when the test runs as root. Without that right they are made here from the same lines."""
import errno
import gzip
import os
from pathlib import Path
import re
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import count  # noqa: E402
import loop  # noqa: E402

BOTH = pytest.mark.parametrize("name", loop.CONNECTIONS)
PANIC = "[  219.004032] Kernel panic - not syncing: sysrq triggered crash\r\n"


def free_port():
    with socket.create_server(("127.0.0.1", 0)) as s:
        return s.getsockname()[1]


def machine(folder, *more):
    """machine.py, unchanged, on a free port, once it listens. The port can be taken between the look and the program's own bind; then
    the program ends with EADDRINUSE and starts again on another port, three times at most. Any other end is told at once, with the
    program's code and what it wrote. A program that lives but does not listen is given 100 tries of 0.1 s, as before. Before its bind
    machine.py calls os.sync() for the whole computer, and that waits for every disk of the computer, not for the program: a look
    that finds it in sync is not counted as a try, for 120 s at most, so a test never waits without end."""
    numbers = folder / "numbers.txt"
    for launch in range(3):
        port = free_port()
        with tempfile.TemporaryFile(dir=folder) as said:
            child = subprocess.Popen([sys.executable, "-I", "-c", (HERE / "machine.py").read_text(), str(numbers), str(port), *more], stderr=said)
            tries, end = 0, time.monotonic() + 120
            while tries < 100:
                if child.poll() is not None:
                    break
                try:
                    socket.create_connection(("127.0.0.1", port), 1).close()
                except OSError:
                    if not (in_sync(child) and time.monotonic() < end):
                        tries += 1
                    time.sleep(0.1)
                    continue
                if child.poll() is None:
                    return child, port
                break
            else:
                where = waits(child, numbers)
                child.kill()
                child.wait()
                raise AssertionError(f"the machine's program does not listen on port {port}; {where}")
            child.wait()
            said.seek(0)
            words = said.read().decode(errors="replace")
        if f"[Errno {errno.EADDRINUSE}]" not in words or launch == 2:
            raise AssertionError(f"the machine's program ended with code {child.returncode} on port {port}: {words}")
        # machine.py writes its start before its bind; only the start of the program that listens may stand there.
        numbers.unlink(missing_ok=True)


def in_sync(child):
    """Whether a thread of the program is in sync, the system call of os.sync() (162 on x86_64), as /proc says."""
    try:
        return any((task / "syscall").read_text().split()[0] == "162" for task in Path(f"/proc/{child.pid}/task").iterdir())
    except OSError:
        return False


def waits(child, numbers):
    """Where a program that lives but does not listen waits: whether it wrote its start, and for each of its threads its state and the
    system call it is in. machine.py calls fsync and then os.sync() for the whole computer between its start and its bind, so a slow
    disk anywhere on the computer shows here as sync."""
    started = numbers.exists() and f" {child.pid}\n" in numbers.read_text()
    names = {"0": "read", "1": "write", "7": "poll", "23": "select", "34": "pause", "35": "nanosleep", "74": "fsync", "75": "fdatasync",
             "162": "sync", "202": "futex", "230": "clock_nanosleep", "running": "running"}
    threads = []
    try:
        for task in sorted(Path(f"/proc/{child.pid}/task").iterdir()):
            state = (task / "stat").read_text().rsplit(")", 1)[1].split()[0]
            try:
                call = (task / "syscall").read_text().split()[0]
            except OSError:
                call = "unknown"
            threads.append(f"{task.name} {state} {names.get(call, call)}")
    except OSError as error:
        threads.append(f"not readable ({error})")
    return f"it wrote its start: {'yes' if started else 'no'}; its threads: {', '.join(threads)}"


def test_a_program_that_lives_but_does_not_listen_says_where_it_waits(tmp_path, monkeypatch):
    popen, children, sleeps, pause = subprocess.Popen, [], [], time.sleep

    def waits_for_nothing(args, **more):
        children.append(popen([*args[:3], "import signal; signal.pause()"], **more))
        called = Path(f"/proc/{children[-1].pid}/syscall")
        for _ in range(100):  # Until it sits in pause, so that the looks without their sleep find it there.
            if called.read_text().split()[0] == "34":
                break
            pause(0.05)
        return children[-1]

    monkeypatch.setattr(subprocess, "Popen", waits_for_nothing)
    monkeypatch.setattr(time, "sleep", sleeps.append)
    with pytest.raises(AssertionError, match=r"does not listen on port [0-9]+; it wrote its start: no; its threads: [0-9]+ S pause"):
        machine(tmp_path)
    child, = children
    assert sleeps == [0.1] * 100 and child.returncode is not None


def test_looks_that_find_the_program_in_sync_are_not_tries_for_120_s_at_most(tmp_path, monkeypatch):
    popen, children, sleeps, now = subprocess.Popen, [], [], [0.0]
    monkeypatch.setattr(subprocess, "Popen", lambda args, **more: children.append(popen([*args[:3], "import signal; signal.pause()"], **more)) or children[-1])
    monkeypatch.setattr(time, "sleep", lambda s: (sleeps.append(s), now.__setitem__(0, now[0] + s)))
    monkeypatch.setattr(time, "monotonic", lambda: now[0])
    monkeypatch.setitem(globals(), "in_sync", lambda child: True)
    with pytest.raises(AssertionError, match="does not listen"):
        machine(tmp_path)
    # About 1200 looks of 0.1 s in sync until the 120 s are over (one more or less as the sum of 0.1 s rounds), then the 100 tries.
    assert 1299 <= len(sleeps) <= 1301 and children[0].returncode is not None


def taken_port():
    """A port that a socket here holds without listening: machine.py's bind on it ends with EADDRINUSE."""
    held = socket.socket()
    held.bind(("0.0.0.0", 0))
    return held, held.getsockname()[1]


def test_a_port_taken_before_the_machine_binds_is_left_for_another(tmp_path, monkeypatch):
    held, busy = taken_port()
    with held:
        ports = [busy]
        own = free_port
        monkeypatch.setitem(globals(), "free_port", lambda: ports.pop() if ports else own())
        child, port = machine(tmp_path)
        try:
            assert port != busy and child.poll() is None
            start, = (tmp_path / "numbers.txt").read_text().splitlines()
            assert start.startswith("start ") and start.endswith(f" {child.pid}")
        finally:
            child.kill()
            child.wait()


def test_three_taken_ports_are_told_with_what_the_program_said(tmp_path, monkeypatch):
    held, busy = taken_port()
    with held:
        monkeypatch.setitem(globals(), "free_port", lambda: busy)
        with pytest.raises(AssertionError, match=rf"(?s)ended with code 1 on port {busy}.*\[Errno {errno.EADDRINUSE}\]"):
            machine(tmp_path)


def test_a_program_that_ends_at_once_is_told_at_once(tmp_path, monkeypatch):
    popen, sleeps = subprocess.Popen, []

    def ends_at_once(args, **more):
        child = popen([*args[:3], "import sys; sys.stderr.write('planted'); sys.exit(17)"], **more)
        child.wait()  # Ended before the first look, however fast the looks come without their sleep.
        return child

    monkeypatch.setattr(subprocess, "Popen", ends_at_once)
    monkeypatch.setattr(time, "sleep", sleeps.append)
    with pytest.raises(AssertionError, match="ended with code 17 on port [0-9]+: planted"):
        machine(tmp_path)
    assert len(sleeps) < 10


def callers(folder, port):
    its = [kind(("127.0.0.1", port), folder) for kind in (loop.Caller, loop.Listener)]
    for one in its:
        one.start()
    return its


def lines(its, count):
    end = time.monotonic() + 30
    while min(one.own.count for one in its) < count:
        assert time.monotonic() < end and not any(one.ended for one in its)
        time.sleep(0.01)


def packets(rows, asks=True):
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
        if asks:
            add(int(asked) // 10**6, True, 24, ours, len(number) + 1)
            ours += len(number) + 1
        add(int(came) // 10**6, False, 24, its, len(line) + 1)
        its += len(line) + 1
    return b"".join(out)


@pytest.fixture(scope="module")
def real(tmp_path_factory):
    """Some seconds of the real caller and the real program, and one silence as a crash makes it."""
    folder = tmp_path_factory.mktemp("real")
    child, port = machine(folder)
    try:
        its = callers(folder, port)
        lines(its, 25)
        (folder / "panics.txt").write_text(f"{loop.now()} {loop.now() + 1000} A\n")
        os.kill(child.pid, 19)
        time.sleep(0.9)
        os.kill(child.pid, 18)
        lines(its, 50)
        for one in its:
            one.end()
            assert one.ended is None and one.own.wrong is None
            assert one.longest(0, loop.now())[0] > 850
    finally:
        child.kill()
        child.wait()
    for name in loop.CONNECTIONS:
        if not (folder / f"{name}.pcap").exists():
            (folder / f"{name}.pcap").write_bytes(packets(lines_of(folder, name), name == "asks"))
    (folder / "console-A.txt").write_text("a start\r\n" + PANIC + "---[ end Kernel panic - not syncing: sysrq triggered crash ]---\r\n")
    (folder / "console-B.txt").write_text("a start\r\n")
    return folder


@pytest.fixture
def series(real, tmp_path):
    return Path(shutil.copytree(real, tmp_path / "series"))


def both(folder, capsys):
    """What the loop's own count says of it and what the second counter says, each as its code and its words."""
    found = [loop.again(folder, name) for name in loop.CONNECTIONS]
    code = count.main(folder)
    return (0 if all(good for _, good in found) else 1, "\n".join(text for text, _ in found)), (code, capsys.readouterr().out)


def only(name, text, said):
    """Both counters blame this connection and not the other one."""
    other = next(one for one in loop.CONNECTIONS if one != name)
    return f"{name}: LOST" in text and f"{other}: HELD" in text and f"LOST: the connection that {name}" in said and f"HELD: the connection that {other}" in said


def lines_of(folder, name):
    return (folder / f"{name}.txt").read_text().splitlines()


def write(folder, name, rows, own=None):
    """The lines of one connection as they are now, and the packets that would have carried them. `own` is the machine's file."""
    (folder / f"{name}.txt").write_text("".join(row + "\n" for row in rows))
    (folder / f"{name}.pcap").write_bytes(packets(rows, name == "asks"))
    if own is not None:
        (folder / "numbers.txt").write_text("".join(row + "\n" for row in own))


def changed(row, place, to):
    words = row.split(" ")
    words[3 + place] = to
    return " ".join(words)


def test_a_good_series_is_held_by_both(series, capsys):
    (own, text), (second, said) = both(series, capsys)
    assert (own, second) == (0, 0), said
    assert text.count(": HELD: ") == 2 and said.count("HELD: ") == 3 and said.endswith("\nHELD\n")
    assert "The servers panicked 1 times: A 1, B 0." in said and said.count("  1 silences at a panic, ") == 2 and said.count("and 0 of them were over 600 ms") == 2


@BOTH
def test_the_packets_of_the_good_series_are_made_as_they_are_read(series, capsys, name):
    write(series, name, lines_of(series, name))
    assert both(series, capsys)[1][0] == 0


@BOTH
def test_a_line_that_never_came(series, capsys, name):
    rows = lines_of(series, name)
    write(series, name, rows[:20] + rows[21:])
    (own, text), (second, said) = both(series, capsys)
    assert own == second == 1 and only(name, text, said)
    assert "a line is missing" in text and "a line came twice, or one is missing" in said and "lines in the machine's file never came, 1 times: 1" in said


@BOTH
def test_a_line_that_came_twice(series, capsys, name):
    rows = lines_of(series, name)
    write(series, name, rows[:21] + rows[20:])
    (own, text), (second, said) = both(series, capsys)
    assert own == second == 1 and only(name, text, said)
    assert "a line came twice" in text and "a line came twice, or one is missing" in said and "lines came that are not in the machine's file" in said


@BOTH
def test_a_line_for_another_number(series, capsys, name):
    rows = lines_of(series, name)
    rows[20] = changed(rows[20], 1, "20")
    write(series, name, rows)
    (own, text), (second, said) = both(series, capsys)
    assert own == second == 1 and only(name, text, said)
    assert "the line for 20 came as the one for 21" in text and "a line is for another number" in said and "the machine wrote another line than came" in said


def replaced(series, name, begin, *changes):
    """From this line on something else stands in the lines of one connection, in the machine's file as well."""
    rows, own, say = lines_of(series, name), (series / "numbers.txt").read_text(), "say " if name == "listens" else ""
    for at in range(begin, len(rows) - (name == "listens")):
        old = rows[at].split(" ", 3)[3]
        for place, to in changes:
            rows[at] = changed(rows[at], place, to)
        assert own.count(f"\n{say}{old}\n") == 1
        own = own.replace(f"\n{say}{old}\n", f"\n{say}{rows[at].split(' ', 3)[3]}\n")
    return rows, own.splitlines()


@BOTH
def test_a_wrong_page(series, capsys, name):
    write(series, name, *replaced(series, name, 30, (6, "1")))
    (first, text), (second, said) = both(series, capsys)
    assert first == second == 1 and only(name, text, said)
    assert "1 pages of the machine's memory were wrong when it answered 31" in text and "the machine found wrong pages in its memory" in said
    assert len(re.findall(", [0-9]+ times: ", said)) == 1, said


@BOTH
@pytest.mark.parametrize("place, to, one, other", [(2, "00000000-1111-2222-3333-444444444444", "another start answers 31", "not one start of the machine answered"),
                                                   (3, "0123456789abcdef", "another start answers 31", "not one start of its program answered")])
def test_a_second_start(series, capsys, name, place, to, one, other):
    """Also when that start went on with the count, so that no number is missing."""
    rows, own = replaced(series, name, 30, (place, to))
    words = own[0].split(" ")
    words[place - 1] = to
    write(series, name, rows, [*own, " ".join(words)])
    (first, text), (second, said) = both(series, capsys)
    assert first == second == 1 and only(name, text, said)
    assert one in text and other in said and "LOST: the machine\n  the machine's file has not one start" in said


@BOTH
def test_a_connection_that_was_opened_again(series, capsys, name):
    """The lines alone would not show this: only the packets do."""
    path, rows = series / f"{name}.pcap", lines_of(series, name)
    data, again = path.read_bytes(), packets(rows[40:], name == "asks")[24:]
    for here, there in ((5000, 6000), (6000, 5000)):
        again = again.replace(struct.pack(">HH", here, there), struct.pack(">HH", *(5001 if port == 5000 else port for port in (here, there))))
    path.write_bytes(data + again)
    second, said = both(series, capsys)[1]
    assert second == 1 and "the packets show not one connection" in said


@BOTH
@pytest.mark.parametrize("flags, words", [(4, "a packet broke the connection off"), (17, "a packet ended the connection")])
def test_a_connection_that_ended(series, capsys, name, flags, words):
    rows = lines_of(series, name)[:50]
    asked, came, number, _ = rows[-1].split(" ", 3)
    write(series, name, rows[:-1] + [f"{asked} {came} {number} ConnectionResetError: [Errno 104] Connection reset by peer"])
    data = bytearray(packets(rows[:-1], name == "asks"))
    data[len(data) - 40 + 33] = flags
    (series / f"{name}.pcap").write_bytes(data)
    (own, text), (second, said) = both(series, capsys)
    assert own == second == 1 and only(name, text, said)
    assert "no line of the machine came" in text and "the caller got no line for its number" in said and words in said


def test_a_listener_that_was_cut_off(series, capsys):
    """Each line of it came, but the machine never said that it stopped."""
    write(series, "listens", lines_of(series, "listens")[:-1])
    (own, text), (second, said) = both(series, capsys)
    assert own == second == 1 and only("listens", text, said)
    assert "it did not end in order" in text and "it did not end in order" in said


def test_a_crash_that_no_caller_noticed(series, capsys):
    with (series / "console-B.txt").open("a") as file:
        file.write(PANIC)
    second, said = both(series, capsys)[1]
    assert second == 1 and "the consoles have other panics than those that were seen, 1 times" in said
    # Its time is known now, and it is at the end, where both callers had their lines.
    last = int(lines_of(series, "asks")[-2].split(" ")[1])
    with (series / "panics.txt").open("a") as file:
        file.write(f"{last - 1000} {last} B\n")
    second, said = both(series, capsys)[1]
    assert second == 1 and "HELD: the machine" in said and said.count("a crash that this caller did not notice, 1 times: panic 2, of server B") == 2


@BOTH
def test_a_crash_after_which_nothing_came(series, capsys, name):
    begin = int((series / "panics.txt").read_text().split()[0])
    write(series, name, [row for row in lines_of(series, name) if int(row.split(" ")[1]) < begin])
    second, said = both(series, capsys)[1]
    assert second == 1 and "no line came after a crash, 1 times: panic 1, of server A" in said and "did not notice" not in said


def test_a_long_silence_at_another_time_is_not_that_of_the_crash(series, capsys):
    """There are as many long silences as panics, and still the crash was not noticed."""
    first = int(lines_of(series, "asks")[1].split(" ")[1])
    (series / "panics.txt").write_text(f"{first - 1000 - 5 * 10**9} {first - 5 * 10**9} A\n")
    second, said = both(series, capsys)[1]
    assert second == 1 and said.count("a crash that this caller did not notice, 1 times: panic 1, of server A") == 2
    assert said.count("and 1 of them were over 600 ms") == 0 and said.count("no silence at a panic, the longest was") == 2


def test_the_look_at_the_consoles(tmp_path):
    for name in "AB":
        (tmp_path / name).write_text(PANIC)  # From before: it does not count.
    child = subprocess.Popen([sys.executable, "-I", str(HERE / "panics.py"), str(tmp_path / "panics"), *(f"{name}={tmp_path / name}" for name in "AB")])
    try:
        while not (tmp_path / "panics").exists():
            time.sleep(0.01)
        time.sleep(0.1)
        begun = loop.now()
        for piece in (PANIC[:30], PANIC[30:], "---[ end Kernel panic - not syncing: sysrq triggered crash ]---\r\n"):
            with (tmp_path / "B").open("a") as file:
                file.write(piece)
            time.sleep(0.1)
    finally:
        child.terminate()
        child.wait()
    (before, seen, name), = map(str.split, (tmp_path / "panics").read_text().splitlines())
    assert name == "B" and begun < int(before) < int(seen) < loop.now() and int(seen) - int(before) < 10**8


@pytest.mark.parametrize("name", ["asks.txt", "listens.txt", "asks.pcap", "listens.pcap", "numbers.txt", "panics.txt", "console-A.txt"])
def test_a_missing_file_is_no_count(series, capsys, name):
    (series / name).unlink()
    if name.startswith("console"):
        (series / "console-B.txt").unlink()
    assert count.main(series) == 2 and "NOT COUNTED" in capsys.readouterr().out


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
    for its in (text[text.index("def talk("):text.index("def speak(")], text[text.index("def speak("):]):
        assert 0 < its.index("os.write(file, ") < its.index("os.fdatasync(file)") < its.index("connection.sendall(line)")


def test_a_line_that_does_not_come_is_written_down(tmp_path):
    """The loop ends while a line is still due, as after a crash that took both connections."""
    child, port = machine(tmp_path)
    try:
        its = callers(tmp_path, port)
        lines(its, 5)
        os.kill(child.pid, 19)
        time.sleep(0.3)
        for one in its:
            one.end()
            assert not one.is_alive()
            assert lines_of(tmp_path, one.NAME)[-1].endswith("ConnectionError: no line came until the end")
            assert loop.again(tmp_path, one.NAME)[1] is False
    finally:
        os.kill(child.pid, 18)
        child.kill()
        child.wait()


def test_the_listener_says_nothing_in_between(tmp_path):
    """So after a crash the machine has to speak first there."""
    with socket.create_server(("127.0.0.1", 0)) as door:
        one = loop.Listener(door.getsockname(), tmp_path)
        one.start()
        machine, _ = door.accept()
        with machine:
            machine.settimeout(0.2)
            assert machine.recv(64) == b"listen\n"
            line = "4c5615c3-2a84-457d-a6dc-5d35cbcca6c9 0123456789abcdef 7.000 1 0\n"
            for number in range(1, 6):
                machine.sendall(f"{number} {number} {line}".encode())
                with pytest.raises(TimeoutError):
                    machine.recv(64)
            one.over.set()
            machine.sendall(f"6 6 {line}".encode())
            assert machine.recv(64) == b"stop\n"
            machine.sendall(b"stopped\n")
            assert machine.recv(64) == b""
        one.join(5)
    assert not one.is_alive() and one.ended is None and loop.again(tmp_path, "listens")[1]


def test_the_seed_says_the_same_each_time():
    drawn = loop.plan(7, 100)
    assert drawn == loop.plan(7, 100) != loop.plan(8, 100)
    assert loop.plan(7, 5) == drawn[:5]
    assert {processor for _, processor in drawn} == {0, 1} and all(90 <= pause <= 110 for pause, _ in drawn)


def test_the_time_of_day_is_the_next_one():
    at = loop.when("05:40")
    assert 0 < at - time.time() <= 86400 and time.strftime("%H:%M", time.gmtime(at)) == "05:40"


@pytest.mark.parametrize("last", ["goes on", "still waits for its disks after 1000 ms, and nothing here waits with it: boot, data"])
def test_a_machine_that_runs_has_one_of_two_last_words(last):
    before = "[    1.2] raise-next:   1031 ms machine mch_1 runs, and waits for its disks: boot, data\r\n"
    assert loop.RUNS.search(before) is None
    assert loop.RUNS.search(before + f"[    2.2] raise-next:   2031 ms machine mch_1 {last}\r\n")[1] == "2031"


@pytest.mark.parametrize("last", ["does NOT go on: it ran again, and was ended: x", "is back, and stands still as it did"])
def test_a_machine_that_does_not_run_has_other_words(last):
    assert loop.RUNS.search(f"raise-next:   1031 ms machine mch_1 {last}\r\n") is None


def test_what_is_read_of_a_server_is_what_it_says(monkeypatch):
    said = "\n".join([loop.YES, loop.NONE, "0", "4c5615c3-2a84-457d-a6dc-5d35cbcca6c9", "Mem:            1768         877         700           1         300         891", "7040 926"])
    monkeypatch.setattr(loop, "on", lambda *_: said + "\n")
    one = object.__new__(loop.Loop).status("61")
    assert one == dict(lines=[loop.YES, loop.NONE], code=0, memory=[1768, 877, 700, 1, 300, 891], drives=[7040, 926])
