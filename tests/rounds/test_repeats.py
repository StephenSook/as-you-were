"""Why ten of the 100 crashes were silent for longer: the page says what the packets say, and the program can say the opposite."""
import importlib.util
import re
import struct
import subprocess
import sys
from pathlib import Path

import pytest

FOLDER = Path(__file__).resolve().parents[2] / "results/rented-4"
# By its path: tests/rounds has another program of this name, and one run of all tests would take whichever came first.
SPEC = importlib.util.spec_from_file_location("repeats_of_the_hundred", FOLDER / "repeats.py")
repeats = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(repeats)

CALLER, MACHINE = b"\x0a\x00\x00\x01", b"\x0a\x00\x00\x02"
REPEATS = (0.21, 0.43, 0.85, 1.7, 3.4)


def packet(time, sender, number, confirmed, size, stamp, echo):
    ports = (40000, 80) if sender == CALLER else (80, 40000)
    tcp = struct.pack(">HHIIBBHHH", *ports, number, confirmed, 8 << 4, 16, 0, 0, 0) + b"\x01\x01\x08\x0a" + struct.pack(">II", stamp, echo)
    other = MACHINE if sender == CALLER else CALLER
    ip = struct.pack(">BBHHHBBH", 0x45, 0, 20 + len(tcp) + size, 0, 0, 64, 6, 0) + sender + other + tcp + bytes(size)
    return struct.pack("<4I", int(time), round(time % 1 * 1e6), len(ip), len(ip)) + ip


def recorded(arrived, asked=True):
    """One question and its answer, then the crash at 10 s. The next question is sent then, and `arrived` is the sending that the machine got."""
    rows = [packet(9.9, CALLER, 1000, 5000, 50, 1, 0), packet(10, MACHINE, 5000, 1050, 700, 900, 1)]
    if asked:
        times = [10.01, *(10.01 + after for after in REPEATS)]
        back = 12 if arrived == 0 else times[arrived] + 0.02
        rows += [packet(t, CALLER, 1050, 5700, 50, 100 + n, 900) for n, t in enumerate(times) if t < back]
        # Back after 2 s, it sends its old answer again and says what it has.
        has = 1100 if arrived == 0 else 1050
        rows.append(packet(12, MACHINE, 5000, has, 700, 901, 100 if arrived == 0 else 1))
        if arrived:
            rows.append(packet(back, MACHINE, 5700, 1100, 700, 902, 100 + arrived))
    else:
        rows.append(packet(12, MACHINE, 5700, 1050, 700, 901, 1))
    rows = sorted(rows, key=lambda row: struct.unpack("<2I", row[:8]))
    return struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, 101) + b"".join(rows)


def test_the_kept_output_is_what_the_program_says_of_the_packets():
    again = subprocess.run([sys.executable, "-B", str(FOLDER / "repeats.py")], capture_output=True, text=True, encoding="utf-8")
    assert again.returncode == 0, again.stderr
    assert again.stdout == (FOLDER / "repeats.txt").read_text(encoding="utf-8")


def test_the_table_of_the_page_is_that_output():
    said = {"none": [], "first": [], "repeat": []}
    for line in (FOLDER / "repeats.txt").read_text(encoding="utf-8").splitlines():
        if one := re.match(r"h-\d{3}: the caller heard nothing for (\d+) ms\. (.*)", line):
            sendings = {int(n) for n in re.findall(r"confirmed sending (\d+)", one[2])}
            said["none" if not sendings else "first" if sendings == {1} else "repeat"].append(int(one[1]))
    assert sum(map(len, said.values())) == 100
    page = (FOLDER / "README.md").read_text(encoding="utf-8").split("## Why ten rounds were silent for longer")[1].split("\n## ")[0]
    table = [[cell.strip() for cell in row.strip("|").split("|")] for row in page.splitlines() if row.startswith("|")][2:]
    assert [row[1:] for row in table] == [[str(len(ms)), f"{min(ms):,} to {max(ms):,} ms"] for ms in said.values()]
    assert f"{len(said['first'])} of the {len(said['none'] + said['first'])} other rounds have such a try too" in page


@pytest.mark.parametrize("arrived, sent", [(0, 5), (5, 6)])
def test_it_tells_the_first_sending_from_a_repeat(arrived, sent):
    (times, which), = repeats.look(recorded(arrived))
    assert (len(times), which) == (sent, arrived)


def test_it_says_when_no_question_was_open():
    assert repeats.look(recorded(0, asked=False)) == []
