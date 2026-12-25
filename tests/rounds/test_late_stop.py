# SPDX-License-Identifier: Apache-2.0
"""The crashes of results/late-stop, judged again from their raw files. What the page says of them has to be what comes out."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile

import pytest

import below

ROOT = Path(__file__).resolve().parents[2]
COUNT = ROOT / "tests/rounds/cpu/count.py"
KEPT = ROOT / "results/late-stop"
PAGE = (KEPT / "README.md").read_text()
# The crashes of rented real servers in which a second Linux came up.
REAL = ("metal/age", "metal/long-stay/stay-1", "rented-1/r-?", "rented-2/b-?", "rented-commit-1", "rented-controls-1/c-no-*",
        "rented-controls-2/d-no-*", "rented-traps-1/across-*")


def said(folder):
    """The console of a round. A crash can cut a character of more than one byte in two."""
    return (folder / "console.txt").read_text(encoding="utf-8", errors="replace")


def judged(folder):
    rounds = sorted(path for path in folder.iterdir() if path.is_dir())
    done = subprocess.run([sys.executable, "-I", COUNT, *rounds], capture_output=True, text=True, timeout=300)
    assert not done.stderr
    lines = [line for line in done.stdout.splitlines() if re.match(r"(RIGHT|WRONG|INVALID|INCOMPLETE) ", line)]
    facts = [json.loads(line) for line in done.stdout.splitlines() if line.startswith(" ")]
    assert len(rounds) == len(lines) == len(facts)
    return list(zip([path.name for path in rounds], lines, facts))


@pytest.mark.parametrize("side", ["before", "after"])
def test_the_files_are_those_of_the_day(side):
    sums = dict(reversed(line.split("  ./", 1)) for line in (KEPT / side / "SHA256SUMS").read_text().splitlines())
    found = {path.relative_to(KEPT / side).as_posix() for path in (KEPT / side).rglob("*") if path.is_file()}
    assert found - {"SHA256SUMS"} == set(sums)
    for name, digest in sums.items():
        assert hashlib.sha256((KEPT / side / name).read_bytes()).hexdigest() == digest, name


def test_before_the_repair_the_machine_goes_on_as_if_nothing_were_wrong():
    rounds = judged(KEPT / "before")
    assert len(rounds) == 3
    for name, line, facts in rounds:
        assert line.startswith("WRONG") and "processor 3 of the server stopped only during the copying, and nothing says so" in line
        assert re.search(r"^round: +\d+ ms went on", said(KEPT / "before" / name), re.M)
        assert f"{-facts['last_stop_us'] / 1e6:.6f}" in PAGE


def test_after_the_repair_it_is_refused_with_the_number_of_the_processor():
    rounds = judged(KEPT / "after")
    assert len(rounds) == 3
    for name, line, facts in rounds:
        assert line.startswith("RIGHT") and facts["refused"] in PAGE
        assert " ms went on" not in said(KEPT / "after" / name)
        assert f"{-facts['last_stop_us'] / 1e6:.6f}" in PAGE


def test_only_what_reads_the_record_differs_between_the_two():
    before, after = (dict(reversed(line.split("  ")) for line in (KEPT / side / "where.txt").read_text().splitlines()
                          if re.match("[0-9a-f]{64}  ", line)) for side in ("before", "after"))
    assert before.keys() == after.keys()
    assert {name for name in before if before[name] != after[name]} == {"cpu-round", "raise", "raise-state", "late.ko"}


def test_the_page_quotes_the_broken_machine_word_for_word():
    console = [line.rstrip() for line in said(KEPT / "before/2-busy-late-3").splitlines()]
    quoted = re.search(r"```\n(\[.*?)```", PAGE, re.S)[1].splitlines()
    assert len(quoted) == 6 and all(line in console for line in quoted)
    broke = [path.parent.name for path in (KEPT / "before").glob("*/console.txt") if "Oops: " in said(path.parent)]
    assert broke == ["2-busy-late-3"]


def test_no_processor_of_a_real_server_was_late():
    """Linux alone waits 1000 ms for one that does not answer."""
    waited = []
    for name in REAL:
        for folder in (ROOT / "results").glob(name):
            console = said(folder)
            ages = re.findall(r"all 12 processors of the dead Linux stopped, (\d+) ms ago", console)
            assert len(set(ages)) == 1, folder
            waited.append(int(ages[0]))
    assert f"In the {len(waited)} kept crashes of our rented real servers it is {min(waited)} to {max(waited)} ms" in " ".join(PAGE.split())


def losses(console, far):
    """Of each time that the machine's program says of more missed traps than before: whether that was before the crash."""
    sent = json.loads(re.search(r"^round: stop (.*)$", console, re.M)[1])["sent"]
    said = [(int(line), int(bad)) for line, bad in re.findall(r"^\d+ n=(\d+) .*?bad_traps=(\d+)", far, re.M)]
    assert said and said[0][1] == 0
    return [line <= sent for (_, before), (line, now) in zip(said, said[1:]) if now > before]


def test_ordinary_crashes_are_not_refused(tmp_path):
    with tarfile.open(KEPT / "ordinary.tar.xz") as packed:
        packed.extractall(tmp_path, filter="data")
    folder = tmp_path / "ordinary"
    ran = [line for line in (KEPT / "after/where.txt").read_text().splitlines() if not line.endswith("late.ko")]
    assert (folder / "where.txt").read_text().splitlines() == ran
    rounds = judged(folder)
    assert len(rounds) == 20
    consoles = [said(folder / name) for name, _, _ in rounds]
    assert not any("FAILED" in console or "stopped only when the copying had begun" in console for console in consoles)
    assert all(re.search(r"^round: +\d+ ms went on", console, re.M) for console in consoles)
    before = [facts["last_stop_us"] for _, _, facts in rounds]
    page = " ".join(PAGE.split())
    assert f"{min(before)} to {max(before)} us" in page
    wrong = [(name, line) for name, line, _ in rounds if not line.startswith("RIGHT")]
    assert all(re.fullmatch(r"WRONG +2-\S+: traps: \d+ wrong", line) for _, line in wrong)
    assert len(wrong) == 5 and all(f"`{name}`" in page for name, _ in wrong)
    lost = [early for (name, _, _), console in zip(rounds, consoles) for early in losses(console, (folder / name / "far.txt").read_text())]
    assert len(lost) == 10 and all(lost)


def test_what_the_page_says_of_the_rounds_before_these():
    lost = {"quiet": [], "busy": []}
    for series in below.LOOSE:
        pack = ROOT / "results" / f"{series}.tar.xz"
        rounds = below.packed(pack) if pack.exists() else [
            {name: (folder / name).read_text(errors="replace") for name in ("far.txt", "round.json", "console.txt") if (folder / name).exists()}
            for folder in sorted((ROOT / "results" / series).iterdir()) if folder.is_dir()]
        for texts in rounds:
            about = json.loads(texts.get("round.json", "{}"))
            if about.get("processors") != 2 or "far.txt" not in texts:
                continue
            try:
                missed = below.crashed(texts)[0]
            except ValueError:  # ignored: a machine that did not go on is not one of the 87
                continue
            lost["quiet" if "quiet" in about["kind"] else "busy"].append(missed > 0)
    every, quiet = lost["quiet"] + lost["busy"], lost["quiet"]
    page = " ".join(PAGE.split())
    assert f"of the {len(every)} older rounds that page counts, {sum(every)} missed some before their crash" in page
    assert f"Only {len(quiet)} of the {len(every)} had a quiet machine, and {sum(quiet)} of these did" in page
