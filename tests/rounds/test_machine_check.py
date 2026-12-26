# SPDX-License-Identifier: Apache-2.0
"""The two rounds of results/machine-check, unpacked and judged again: a processor of server 3 reports that its state is
damaged. What the page says of them has to be what comes out, and one other line in their files has to be seen."""
import json
from pathlib import Path
import re

import pytest

import cluster_sum
import died
import died_sum
import judge
from witness import Violation

RECORDED = Path(__file__).resolve().parents[2] / "results/machine-check"
ROUNDS = ("hardware-1", "hardware-2")
# What judge.py can ask of a machine's folder by itself. died.py leaves no record of the server and of the crash in there,
# and its other checks are about those.
OF_A_MACHINE = (judge.events, judge.same_guest, judge.numbers, judge.replies, judge.proofs, judge.word, judge.stream,
                judge.one_connection, judge.every_packet, judge.disk, judge.console, judge.spoke, judge.questions, judge.order,
                judge.closing)
ERROR = re.compile(r"mce: \[Hardware Error\]|Kernel panic")
OURS = re.compile(r"^raise-(?:first|next): .*", re.M)
OF_THE_HARDWARE = re.compile("hardware|machine check|error|what ended", re.I)


def judged(run):
    """What the judge of these rounds says of one, after every machine's own files were asked too."""
    found = died_sum.judge(run)
    for i in range(died.MACHINES):
        r = judge.Round(run / str(i))
        r.meta, r.case = {"schema": judge.SCHEMA}, "live"
        for check in OF_A_MACHINE:
            check(r)
    return found


def on_the_console(run):
    """What Linux wrote of the error, before its end and at the start of the next one, and what our programs said then."""
    error = [line.rstrip() for line in (run / "last-words.txt").read_text().splitlines() if ERROR.search(line)]
    return error, OURS.findall((run / "next-words.txt").read_text())


def as_recorded(run):
    """The outcome that the page tells: all machines went on, and nothing was said of the hardware."""
    found = judged(run)
    assert (found["way"], found["takeover"], found["second_linux"], found["reset_by_hand_s"]) == ("hardware", True, True, None)
    for on in ("worker-2", "worker-3"):
        here = [m for m in found["machines"] if m["on"] == on]
        assert [(m["went_on"], m["starts"], m["marker"], m["then_on"], m["phase"]) for m in here] == [
            (True, 1, True, on, "running")] * 4
    error, ours = on_the_console(run)
    assert error == (RECORDED / f"{run.name}.txt").read_text().splitlines()
    assert "Kernel panic - not syncing: Fatal local machine check" in "\n".join(error)
    assert "raise-first: it went on in a second Linux with 4 of 4 machines" in ours
    assert not [line for line in ours if OF_THE_HARDWARE.search(line)]
    return found


@pytest.fixture(scope="module")
def roots():
    with cluster_sum.runs(RECORDED, died_sum.MARK) as found:
        yield {root.name: root for root in found}


def test_both_rounds_are_judged_again(roots):
    assert tuple(roots) == ROUNDS
    found = {name: as_recorded(root) for name, root in roots.items()}
    died_sum.once(found)
    page = (RECORDED / "README.md").read_text()
    # The page has the times that the test itself wrote down. The judge holds them against what the callers wrote.
    silent = [[m["silent_s"] for m in json.loads((root / "way.json").read_text())["machines"] if m["on"] == died_sum.HIT]
              for root in roots.values()]
    assert "| No answer from them for | " + " | ".join(f"{min(s)} to {max(s)} s" for s in silent) + " |" in page
    assert "| Machines of that server that went on | 4 of 4 | 4 of 4 |" in page


def other(key, value):
    def change(line):
        row = json.loads(line)
        assert row[key] != value
        return json.dumps(dict(row, **{key: value}))
    return change


OTHER = "way.json says something else of a machine"
# A judge that reads the console too says this, before the page is asked.
CONSOLE = (AssertionError, ValueError), "way.json says something else of the fault|"
ENDED = "raise-first: an error of the hardware ended the dead Linux (machine check)"
# In each of these one line of a file is another one: the file, a word of the line (of several it is the last one), the
# other line, and what says so.
CHANGED = {
    "the start marker of a machine": ("2.jsonl", '"boot"', other("boot", "0" * 36), ValueError, OTHER),
    "the marker on its disk": ("2.jsonl", '"disk"', other("disk", "0" * 64), ValueError, OTHER),
    "a number on an old connection": ("3/guest.jsonl", '"chain"', other("chain", "0" * 64), Violation, "chain_or_challenge"),
    "a question of its caller": ("3/caller.jsonl", '"nonce"', other("nonce", "0" * 64), Violation, "chain_or_challenge"),
    "the word on the console": (
        "last-words.txt", "Kernel panic", lambda line: line.replace("Fatal local machine check", "sysrq"),
        CONSOLE[0], CONSOLE[1] + "not syncing: sysrq"),
    "the status of the processor": (
        "last-words.txt", "Bank 1", lambda line: line.replace(": b2", ": 82"), AssertionError, "Bank 1: 82"),
    "a word of ours on the hardware": (
        "next-words.txt", "raise-first: the server's own", lambda _: ENDED, AssertionError, "ended the dead Linux"),
    "a machine less that went on": (
        "next-words.txt", "4 of 4 machines", lambda line: line.replace("4 of", "3 of"),
        AssertionError, "with 4 of 4 machines' in")}


@pytest.mark.parametrize("what", CHANGED)
@pytest.mark.parametrize("name", ROUNDS)
def test_one_other_line_is_seen(tmp_path, name, what):
    file, word, change, kind, says = CHANGED[what]
    run = cluster_sum.unpack(RECORDED / f"{name}.tar.xz", tmp_path / "run", died_sum.MARK)
    as_recorded(run)
    lines = (run / file).read_text().split("\n")
    at = max(n for n, line in enumerate(lines) if word in line)
    was, lines[at] = lines[at], change(lines[at])
    assert lines[at] != was
    (run / file).write_text("\n".join(lines))
    with pytest.raises(kind, match=says):
        as_recorded(run)
