# SPDX-License-Identifier: Apache-2.0
"""The ten archives of results/hardware-refusal, unpacked and judged again: rounds with a build that looks at what ended
Linux, and one with the release beside them. What the page says of them has to be what comes out, and one other line in
their files has to be seen."""
import json
from pathlib import Path
import re

import pytest

import cluster_sum
import died
import died_sum
import judge
from test_machine_check import CONSOLE, OF_A_MACHINE, OTHER, other
from witness import Violation

RECORDED = Path(__file__).resolve().parents[2] / "results/hardware-refusal"
REFUSAL = re.compile(r"^raise-first: NOT GOING ON: (.+)$", re.M)
UNCLEAR = re.compile(r"^raise-first: (what ended the dead Linux is not known: .+)$", re.M)
REPORTED = "Kernel panic - not syncing: Fatal local machine check"
MACHINE_CHECK = "an error of the hardware ended the dead Linux (machine check)"
FIRMWARE = "an error of the hardware ended the dead Linux (GHES: Fatal hardware error)"
NMI = "what ended the dead Linux is not known: it ended for an NMI, which can be a person's order or an error of the hardware"
# Each round of the page's table: a word of how Linux ended, how many of the four machines went on, why nothing went on, and
# what our second Linux did not know of the end.
ROUNDS = {
    "red-hardware-1": (REPORTED, 4, [], []),
    "ours-hardware-1": (REPORTED, 0, [MACHINE_CHECK], []),
    "ours-hardware-2": (REPORTED, 0, [MACHINE_CHECK], []),
    "ours-firmware-1": ("Kernel panic - not syncing: GHES: Fatal hardware error", 0, [FIRMWARE], []),
    "ours-nmi-1": ("Kernel panic - not syncing: NMI: Not continuing", 4, [], [NMI]),
    "ours-interrupt-1": ("BUG: kernel NULL pointer dereference", 4, [], []),
    "ours-stack-1": ("stack guard page was hit", 4, [], [])}
# They broke off before page.py wrote a verdict: how many of five machines our second Linux says went on.
NO_VERDICT = {"ours-words-kernel-1": 5, "ours-words-read-panic-1": 4}
ALONE, FIRST = "ours-alone-1", "interrupt"  # Server 1, and the one of its three deaths that was played.


def unpacked(name, place):
    return cluster_sum.unpack(RECORDED / f"{name}.tar.xz", place, f"{FIRST}/alone.json" if name == ALONE else died_sum.MARK)


def said(root):
    """What our second Linux said of the end of the first one, and which of that `raise status` told a person later."""
    after, status = ((root / name).read_text() for name in ("next-words.txt", "raise-status.txt"))
    looks = dict(refused=REFUSAL.findall(after), unclear=UNCLEAR.findall(after))
    return dict(looks, told=[why for whys in looks.values() for why in whys if why in status])


def machines_alone(run, those):
    """The machine's own files, for each that did not start again."""
    for i in those:
        r = judge.Round(run / str(i))
        r.meta, r.case = {"schema": judge.SCHEMA}, "live"
        for check in OF_A_MACHINE:
            check(r)


def as_recorded(run):
    """The outcome that the page tells of a round of its table."""
    end, many, refused, unclear = ROUNDS[run.name]
    found = died_sum.judge(run)
    machines_alone(run, [m["machine"] for m in found["machines"] if m["went_on"]])
    for on, went_on in ((died_sum.HIT, many == 4), ("worker-2", True)):
        here = [m for m in found["machines"] if m["on"] == on]
        assert [(m["went_on"], m["starts"], m["marker"], m["then_on"], m["phase"]) for m in here] == [
            (went_on, 1 if went_on else 2, True, on, "running")] * 4
    assert end in (run / "last-words.txt").read_text()
    assert said(run) == found["looks"] == dict(refused=refused, unclear=unclear, told=refused + unclear)
    wake = died_sum.rows(run / "wakes.jsonl")[-1]
    assert (wake["went_on"], wake["reasons"], wake.get("unclear")) == (many == 4, refused, *(unclear or [None]))
    return found, wake.get("looked_us")


@pytest.fixture(scope="module")
def roots(tmp_path_factory):
    place = tmp_path_factory.mktemp("unpacked")
    return {name: unpacked(name, place / name) for name in (*ROUNDS, *NO_VERDICT, ALONE)}


@pytest.fixture(scope="module")
def page():
    return (RECORDED / "README.md").read_text()


def test_each_archive_is_a_round_of_the_list_and_each_has_its_end():
    archives = {path.name.removesuffix(".tar.xz") for path in RECORDED.glob("*.tar*")}
    assert archives == {*ROUNDS, *NO_VERDICT, ALONE}
    ends = dict(re.findall(r"^  [\d:]{8} (\S+) ended with (\d+)$", (RECORDED / "orders.txt").read_text(), re.M))
    # The release is asked for what only the later build does. The last entry has the end of server 1 after it.
    wrong = {"red-hardware-1", "ours-hardware-2", *NO_VERDICT}
    assert {name.replace("/", "-"): end for name, end in ends.items()} == {
        name: str(int(name in wrong)) for name in archives - {ALONE}}


def test_the_rounds_of_the_table_are_judged_again(roots, page):
    found = {name: as_recorded(roots[name]) for name in ROUNDS}
    died_sum.once({name: one for name, (one, _) in found.items()})
    rows = [re.split(r" *\| *", line.strip("| ")) for line in page.splitlines() if line.startswith("| `")]
    before = None
    for name, (one, _) in found.items():
        (_, _, machines, words, silent), = [row for row in rows if row[0].startswith(f"`{name}`")]
        _, many, refused, unclear = ROUNDS[name]
        assert machines.startswith(f"{many} went on")
        words = before if words == "the same" else words
        assert words == (f'"{(refused + unclear)[0]}"' if refused + unclear else "nothing")
        told = json.loads((roots[name] / "way.json").read_text())["machines"]
        times = [m["silent_s"] for m in told if m["on"] == died_sum.HIT]
        assert silent == f"{min(times)} to {max(times)} s"
        before = words


def test_the_first_death_of_server_1_and_the_time_of_a_look(roots, page):
    root = roots[ALONE]
    one, wake = json.loads((root / FIRST / "alone.json").read_text()), died_sum.rows(root / FIRST / "wakes.jsonl")[-1]
    assert (one["server"], one["way"], one["second_linux"], one["works"]) == (1, FIRST, True, True)
    assert said(root / FIRST) == one["looks"] == dict(refused=[], unclear=[], told=[]) and wake["went_on"]
    assert "raise-first: it went on in a second Linux\n" in (root / FIRST / "next-words.txt").read_text()
    # The second death broke off before anything was written, and the third did not begin.
    assert {path.name: len(list(path.iterdir())) > 0 for path in root.iterdir()} == {FIRST: True, "unread": False}
    looks = {name: as_recorded(roots[name])[1] for name in ROUNDS}
    assert looks.pop("red-hardware-1") is None
    looks = [us / 1000 for us in (*looks.values(), wake["looked_us"])]
    assert len(looks) == 7 and f"**The look took {min(looks):.2f} to {max(looks):.2f} ms**" in page


def test_the_two_without_a_verdict_have_none(roots, page):
    for name, many in NO_VERDICT.items():
        root = roots[name]
        assert not (root / "page.json").exists() and not (root / "way.json").exists()
        machines_alone(root, range(died.MACHINES))
        after = (root / "next-words.txt").read_text()
        assert f"raise-first: it went on in a second Linux with {many} of 5 machines" in after
        assert not REFUSAL.search(after) and not UNCLEAR.search(after)
        last = died_sum.rows(root / "control.jsonl")[-1]
        # Also the one that had ended is still called "running" by all three, while its server runs four.
        assert last["guests"] == {"worker-2": 4, died_sum.HIT: many} and len(last["said"]) == 3
        for told in last["said"].values():
            assert [m["phase"] for m in told["machine"] if m.get("on") == died_sum.HIT] == ["running"] * 5
        assert f"- `{name}`: " in page
    assert "does NOT go on: the crash wrote nothing down about machine" in after


def without(word):
    return lambda line: line.replace(word, "")


# As in test_machine_check.py: a judge that knows of these looks sees it before the page is asked.
LOOKS = (AssertionError, ValueError), "way.json says something else of what our second Linux saw|"
# The round, its file, a word of the last line that has it, the other line, and what says so.
CHANGED = {
    "the start marker of a machine that went on": (
        "ours-nmi-1", "2.jsonl", '"boot"', other("boot", "0" * 36), ValueError, OTHER),
    "a third start of one that started again": (
        "ours-hardware-1", "2.jsonl", '"boot"', other("boot", "0" * 36), ValueError, OTHER),
    "the marker on the disk of one that started again": (
        "ours-firmware-1", "2.jsonl", '"disk"', other("disk", "0" * 64), ValueError, OTHER),
    "a number on an old connection": (
        "ours-interrupt-1", "3/guest.jsonl", '"chain"', other("chain", "0" * 64), Violation, "chain_or_challenge"),
    "how Linux ended": (
        "ours-stack-1", "last-words.txt", "page was hit", without("guard "), CONSOLE[0], CONSOLE[1] + "guard page"),
    "why nothing went on": (
        "ours-hardware-2", "next-words.txt", "NOT GOING ON", without("NOT "), LOOKS[0], LOOKS[1] + "refused"),
    "what is not known": ("ours-nmi-1", "next-words.txt", "is not known", without("not "), LOOKS[0], LOOKS[1] + "unclear"),
    "what a person is told": (
        "ours-hardware-1", "raise-status.txt", "machine check", without("machine "), LOOKS[0], LOOKS[1] + "told"),
    "a refusal of the release": (
        "red-hardware-1", "next-words.txt", "raise-first: the server's own",
        lambda _: "raise-first: NOT GOING ON: " + MACHINE_CHECK, LOOKS[0], LOOKS[1] + "refused"),
    "the server's own list of its wakes": (
        "ours-firmware-1", "wakes.jsonl", '"went_on"', other("went_on", True), AssertionError, "True")}


@pytest.mark.parametrize("what", CHANGED)
def test_one_other_line_is_seen(tmp_path, what):
    name, file, word, change, kind, says = CHANGED[what]
    run = unpacked(name, tmp_path / "run")
    as_recorded(run)
    lines = (run / file).read_text().split("\n")
    at = max(n for n, line in enumerate(lines) if word in line)
    was, lines[at] = lines[at], change(lines[at])
    assert lines[at] != was
    (run / file).write_text("\n".join(lines))
    with pytest.raises(kind, match=says):
        as_recorded(run)
