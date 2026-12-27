# SPDX-License-Identifier: Apache-2.0
"""The times of the lines against the times of their packets, in copies of the recorded series with a crash hidden by hand."""
from functools import cache
from pathlib import Path

import pytest

import against_packets as against

SERIES = Path(__file__).resolve().parents[2] / "results/hundred/hundred-1"
NAMES = "asks", "listens"


@cache
def file(name):
    return against.read(SERIES, name)


@pytest.fixture
def series(tmp_path):
    for name in ("panics.txt", *(f"{one}.{end}" for one in NAMES for end in ("txt", "pcap"))):
        (tmp_path / name).write_bytes(file(name))
    return tmp_path


def test_the_recorded_series_agrees(capsys):
    assert against.main([SERIES]) == 0
    said = capsys.readouterr().out
    assert "AGREE: 0 faults" in said and said.count("The first line after the silence of each of 100 crashes") == 2


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("crash", [0, 24, 49, 74, 99])
@pytest.mark.parametrize("many", ["the first one", "all until the next crash"])
def test_an_answer_that_is_put_nearer_to_the_crash_is_found(series, capsys, name, crash, many):
    """With only its time in the caller's file changed the silence is shorter there than it was."""
    panics = [int(row.split()[1]) for row in file("panics.txt").decode().splitlines()]
    seen, until = [*panics, 2**63][crash:crash + 2]
    rows = [row.split(" ", 3) for row in file(name + ".txt").decode().splitlines()]
    late = [row for row in rows if len(row) == 4 and seen + 50 * 10**6 < int(row[1]) < until]  # Before that the dying Linux can answer.
    for n, row in enumerate(late[:1] if many == "the first one" else late):
        row[1] = str(seen + 20 * 10**6 + n)
    (series / (name + ".txt")).write_text("".join(" ".join(row) + "\n" for row in rows))
    assert against.main([series]) == 1
    said = capsys.readouterr().out
    assert f"  {name}: line {late[0][2]} came " in said and "before its packet" in said and "NOT IN AGREEMENT" in said


def test_a_clock_that_is_set_right_slowly_is_no_fault():
    """One second later in every 2,500 s. A jump of 20 ms is one."""
    came = [n * 50 * 10**6 for n in range(20000)]
    assert max(map(abs, against.apart(came, [at + 10**15 + at // 2500 for at in came]))) < 1
    assert max(map(abs, against.apart(came, [at + 20 * 10**6 * (at > 10**11) for at in came]))) > 19


@pytest.mark.parametrize("name", ["panics.txt", "asks.txt", "listens.pcap"])
def test_without_a_file_nothing_is_said(series, capsys, name):
    (series / name).unlink()
    assert against.main([series]) == 2 and "NOT READ: FileNotFoundError" in capsys.readouterr().out


def test_a_file_of_packets_that_ends_early_is_not_read(series, capsys):
    data = (series / "asks.pcap").read_bytes()
    (series / "asks.pcap").write_bytes(data[:len(data) // 2])
    assert against.main([series]) == 2 and "NOT READ" in capsys.readouterr().out
