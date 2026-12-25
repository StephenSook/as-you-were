# SPDX-License-Identifier: Apache-2.0
"""The packed series of results/processors, and the ten beside them in results/traps-below, counted again. What the page
says of them has to be what comes out, and no round may be missing on it."""
from collections import Counter
from pathlib import Path
import re
import subprocess
import sys
import tarfile

import pytest

ROOT = Path(__file__).resolve().parents[2]
COUNT = ROOT / "tests/rounds/cpu/count.py"
RECORDED = ROOT / "results/processors"
APART = ROOT / "results/traps-below/after-a-crash"
SERIES = {pack.name.removesuffix(".tar.xz"): [pack] for pack in sorted(RECORDED.glob("*.tar.xz"))}
SERIES["apart"] = sorted(APART.glob("apart-*.tar.xz"))
VERDICTS = ("RIGHT", "WRONG", "INVALID", "INCOMPLETE")


def recorded():
    """What count.txt says of each series."""
    said, of = {}, None
    for line in (RECORDED / "count.txt").read_text().splitlines(keepends=True):
        if line.strip() in SERIES:
            of = said.setdefault(line.strip(), [])
        else:
            of.append(line)
    return {series: "".join(lines) for series, lines in said.items()}


@pytest.mark.parametrize("series", SERIES)
def test_the_packed_rounds_are_counted_again(series, tmp_path):
    for pack in SERIES[series]:
        with tarfile.open(pack) as packed:
            # The packs beside the ten in traps-below hold a round each, and no folder of a series around it.
            packed.extractall(tmp_path / "apart" if series == "apart" else tmp_path, filter="data")
    rounds = sorted(path for path in (tmp_path / series).iterdir() if path.is_dir())
    done = subprocess.run([sys.executable, "-I", COUNT, *rounds], capture_output=True, text=True, timeout=300)
    assert not done.stderr
    assert "".join(line for line in done.stdout.splitlines(keepends=True) if line[0] != " ") == recorded()[series]


# The first cell of a row of the page, the series in it, their kinds of rounds, and what the last cell begins with.
PAGE = [
    ("`one-1`, `one-2`", "one-.", ".*", "30 RIGHT, 1 INCOMPLETE"),
    ("`two-1`, `two-2`", "two-.", ".*", "29 RIGHT, 1 WRONG"),
    ("[`apart-1` to `apart-10`](../traps-below/README.md)", "apart", ".*", "10 RIGHT"),
    ("`loose`", "loose", ".*", "5 RIGHT"),
    ("`interrupt`", "interrupt", ".*", "10 RIGHT"),
    ("`timer-control`", "timer-control", ".*", "7 WRONG, 3 INCOMPLETE"),
    ("`notes-control-1`, `notes-control-2`", "notes-control-.", ".*", "6 WRONG"),
    ("`interrupt-control-1` to `-4`", "interrupt-control-.", ".*", "10 WRONG, 6 INCOMPLETE"),
    ("`offered-1`, `offered-2`", "offered-[12]", ".*", "6 RIGHT"),
    ("`offered-control`", "offered-control", ".*", "4 WRONG"),
    ("`older-1`", "older-1", "[12]-.*", "13 RIGHT, 2 WRONG"),
    ("`older-1`", "older-1", "CONTROL-clock", "5 WRONG"),
    ("`older-1`", "older-1", "CONTROL-registers", "3 WRONG, 2 INCOMPLETE"),
    ("`older-1`", "older-1", "CONTROL-timer", "1 RIGHT, 4 WRONG"),
    ("`older-2`", "older-2", "1-.*", "25 RIGHT, 1 WRONG"),
    ("`older-2`", "older-2", "CONTROL-notes-at-gone", "2 RIGHT"),
    ("`older-3`", "older-3", "[12]-.*", "12 RIGHT, 3 WRONG"),
    ("`older-3`", "older-3", "CONTROL-notes-at-gone-timer", "5 WRONG"),
    ("`older-3`", "older-3", "CONTROL-notes-at-gone", "3 RIGHT, 2 WRONG"),
    ("`trial-1`, `trial-2`", "trial-.", ".*", "3 RIGHT, 2 INCOMPLETE"),
]


def test_the_page_says_what_was_counted_and_leaves_nothing_out():
    rounds = [(series, *re.match(r"(\w+) +(.*)-\d+: ", line).groups())
              for series, text in recorded().items() for line in text.splitlines() if line.startswith(VERDICTS)]
    rows = [line for line in (RECORDED / "README.md").read_text().splitlines() if line.startswith("| ")]
    told = 0
    for cell, series, kind, says in PAGE:
        these = Counter(verdict for name, verdict, of in rounds if re.fullmatch(series, name) and re.fullmatch(kind, of))
        assert ", ".join(f"{these[verdict]} {verdict}" for verdict in VERDICTS if these[verdict]) == says, (series, kind)
        assert [row for row in rows if row.startswith(f"| {cell} |") and f"| {says}" in row], (cell, says)
        told += these.total()
    assert told == len(rounds) > 0
