# SPDX-License-Identifier: Apache-2.0
"""What stops.py reads out of a crash path's room, on made ones: it is read on servers that crashed, and must not say that all
is well when it could not read all, or when a processor stopped too late."""
from pathlib import Path
import struct
import subprocess
import sys

import pytest

STOPS = Path(__file__).with_name("stops.py")
KHZ, NUMBER, RECORD = 3_000_000, 0x1122334455667788, 128 << 10


def room(watch=0x314C4C4954535856, state=3, stopped=(9000, 6000, 4500), unwritten=(), asleep=True):
    """A server with four processors, of which 1 crashed and 3 did not run. `stopped`: by how much before the copying."""
    raw = bytearray(RECORD + 4096 * 2 + 4 * 8192)
    struct.pack_into("<QQIIIIQ", raw, 0, watch, NUMBER, 4, 2, 1, KHZ, 10**12)
    for at in range(4):
        struct.pack_into("<II", raw, 4096 + 8 * at, at * 2, 0 if at == 3 and asleep else NUMBER & 0xFFFFFFFF)
    copied = 10**12 + 3 * KHZ
    struct.pack_into("<8sIIQQQQQQIIIIII", raw, RECORD, b"VXCRASH1", 1, state, NUMBER, 4096, 100, 8192, 0, 0, 4, 8192, 0, 0, 0, 0)
    struct.pack_into("<IIQ", raw, RECORD + 152, KHZ, 1, copied)
    for at, before in enumerate(stopped):
        machine = at if at < 2 else 0xFFFFFFFF
        struct.pack_into("<IIQ", raw, RECORD + 8192 + at * 8192, at not in unwritten, machine, copied - before)
    return bytes(raw)


def read(tmp_path, raw):
    (tmp_path / "room").write_bytes(raw)
    done = subprocess.run([sys.executable, "-I", STOPS, tmp_path / "room"], capture_output=True, text=True, timeout=60)
    assert not done.stderr
    return done.returncode, done.stdout


def test_a_crash_in_which_all_stopped_in_time(tmp_path):
    assert read(tmp_path, room()) == (0, """\
the copying began 3.000 ms after the order to stop, 3000000 kHz
processor 0: stopped 3.000 us before the copying, had a machine's, number 0
processor 1: ran the crash path, stopped 2.000 us before the copying, had a machine's, number 1
processor 2: stopped 1.500 us before the copying, had none of a machine's
3 of 3 processors read, the last one beside 1 stopped 1.500 us before the copying
""")


@pytest.mark.parametrize("stopped, line", [
    ((-3000, 6000, 4500), "processor 0: stopped -1.000 us before the copying, had a machine's, number 0, TOO LATE\n"),
    ((9000, 6000, -3000), "processor 2: stopped -1.000 us before the copying, had none of a machine's, TOO LATE\n"),
])
def test_one_that_stopped_too_late_is_named_and_the_end_is_not_a_good_one(tmp_path, stopped, line):
    code, said = read(tmp_path, room(stopped=stopped))
    assert code == 1 and line in said and said.count("TOO LATE") == 1 and "3 of 3 processors read" in said


@pytest.mark.parametrize("change, line", [
    ({"unwritten": (2,)}, "processor 2: wrote nothing down\n2 of 3 processors read"),
    ({"asleep": False}, "processor 3: wrote nothing down\n3 of 4 processors read"),
])
def test_one_that_is_missing_is_named(tmp_path, change, line):
    code, said = read(tmp_path, room(**change))
    assert code == 1 and line in said


# Each has a name: without one pytest makes it from the bytes, and the environment of stops.py gets too long for Linux.
@pytest.mark.parametrize("raw", [room(state=2), room(watch=5), room()[:RECORD + 12000], b""],
                         ids=["not finished", "another watch", "cut off", "empty"])
def test_what_is_no_whole_record_is_not_read(tmp_path, raw):
    code, said = read(tmp_path, raw)
    assert code == 2 and "cannot be read: " in said
