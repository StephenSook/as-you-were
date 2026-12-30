"""Does next/waits.py see how long a machine and its caller waited after the crash, and refuse a run that shows nothing?"""
import json
from pathlib import Path
import subprocess
import sys

import pytest

SUMS = Path(__file__).resolve().parent / "next/waits.py"
MACHINES = 2
KINDS = "grows", "CONTROL-stays"
GREW = "2485 ms 845 ms: checked\nloaded ends with 0\n"
STAYED = "900 ms NOT PROTECTED: /usr/lib/raise/raise: No such file or directory\nloaded ends with 127\n"


def crash(folder, kind="grows", round=1, machine=30.0, caller=25.0, more=(), first=2500.0, **last):
    """One crash of 2.4 s at second 100 of the machines' clocks and 1000 of the caller's, and one later wait of each.
    `more` is what stood still besides that, in seconds after the crash was asked for, and for how many ms. `first` is how
    long the first answer after the crash took."""
    one = folder / f"{kind}-{round}"
    one.mkdir()
    # The two clocks of this computer, and when it asked for the crash.
    (one / "clocks.json").write_text(json.dumps(dict(time=990.0, raw_ns=5_000_000_000)))
    (one / "crash.txt").write_text("planted=sysrq\nasked_ns=15000000000\nconsole_from=1\nboot_before=b\npanic=so\n")
    for number in range(1, MACHINES + 1):
        stood = {"0": [(40.0, 9.0), (100.1, 2400.0), (103.0, machine)], "1": [(100.2, 2300.0)]}
        stood["0"] += [(100 + at, late) for at, late in more]
        (one / f"stood-{number}.json").write_text(json.dumps(dict(told_at=1030.0, now=130.0, stood=stood)))
        # The numbers that were sent in the crash waited too, each one less long: they belong to it.
        rows = [dict(sent=1000.1, took_ms=first), dict(sent=1001.1, took_ms=1500.0), dict(sent=1003.0, took_ms=caller)]
        rows += [dict(sent=1000 + at, took_ms=late) for at, late in more]
        rows.append(dict(asked=6000, answered=6000, boots=["one"], wrong=[], broke=None) | last)
        (one / f"asked-{number}.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    (one / "steps.txt").write_text(GREW if kind == "grows" else STAYED)
    return one


@pytest.fixture
def run(tmp_path):
    """A folder of one round, without its crashes."""
    (tmp_path / "machines").write_text(f"{MACHINES}\n")
    (tmp_path / "rounds").write_text("1\n")
    return tmp_path


def sums(folder):
    done = subprocess.run([sys.executable, "-I", SUMS, "sum", folder], capture_output=True, text=True)
    assert not done.stderr, done.stderr
    return done.returncode, done.stdout


def rounds(run, count=5, grows=lambda number: {}, stays=lambda number: {}):
    """That many rounds of both kinds, and what the two functions say of each."""
    (run / "rounds").write_text(f"{count}\n")
    for number in range(1, count + 1):
        crash(run, "grows", number, **grows(number))
        crash(run, "CONTROL-stays", number, **stays(number))
    return sums(run)


def test_the_limits_are_kept(run):
    code, said = rounds(run, grows=lambda _: dict(first=2600.0, caller=500.0), stays=lambda _: dict(caller=900.0))
    assert code == 0 and "MISSED" not in said, said
    assert "KEPT: first answer after the crash: median 2600 ms of 10 with raise grow, 2500 ms of 10 without it, 100 ms later, at most 100" in said
    assert "KEPT: longest answer after that with raise grow: 500.0 ms, at most 500" in said


def test_the_first_answer_comes_later_with_raise_grow(run):
    code, said = rounds(run, grows=lambda number: dict(first=2700.0 if number > 2 else 2500.0))
    assert code == 1 and "MISSED: first answer" in said and "KEPT: longest" in said, said


def test_one_answer_of_one_round_takes_too_long(run):
    code, said = rounds(run, grows=lambda number: dict(caller=500.1 if number == 4 else 25.0))
    assert code == 1 and "MISSED: longest" in said and "KEPT: first answer" in said, said


def test_too_few_rounds_decide_nothing(run):
    code, said = rounds(run, 4)
    assert code == 1 and "NOT DECIDED: 4 rounds" in said and "KEPT" not in said, said


def test_the_longest_wait_after_the_crash_of_each_kind(run):
    crash(run, "grows", machine=30.0, caller=25.0)
    crash(run, "CONTROL-stays", machine=6.5, caller=12.0)
    code, said = sums(run)
    assert "grows-1: machines: the crash 2400 ms, then at most 30.0 ms; callers: the crash 2500 ms, then at most 25.0 ms" in said
    assert "CONTROL-stays, longest wait of a machine after the crash: median 6.5 ms, longest 6.5 ms of 1 crashes" in said


def test_a_later_wait_that_is_longer_than_the_crash_is_not_the_crash(run):
    crash(run, "grows", more=[(4.0, 3500.0)])
    crash(run, "CONTROL-stays")
    code, said = sums(run)
    assert "machines: the crash 2400 ms, then at most 3500.0 ms; callers: the crash 2500 ms, then at most 3500.0 ms" in said, said


def test_a_number_sent_in_the_crash_that_comes_long_after_the_others_waited_too(run):
    one = crash(run, "grows")
    crash(run, "CONTROL-stays")
    rows = (one / "asked-1.jsonl").read_text().replace('"sent": 1001.1, "took_ms": 1500.0', '"sent": 1001.1, "took_ms": 3500.0')
    (one / "asked-1.jsonl").write_text(rows)
    code, said = sums(run)
    assert "callers: the crash 2500 ms, then at most 2000.0 ms" in said, said


@pytest.mark.parametrize("last", [dict(answered=5999), dict(boots=["one", "two"]), dict(broke="reset"), dict(wrong=[7])])
def test_a_connection_that_did_not_hold_is_no_number(run, last):
    crash(run, "grows", **last)
    crash(run, "CONTROL-stays")
    code, said = sums(run)
    assert code == 1 and "grows-1: WRONG, the connection did not hold" in said


@pytest.mark.parametrize("name", ["stood-2.json", "asked-1.jsonl", "steps.txt", "clocks.json"])
def test_a_crash_of_which_a_part_is_missing_is_no_number(run, name):
    (crash(run, "grows") / name).unlink()
    crash(run, "CONTROL-stays")
    code, said = sums(run)
    assert code == 1 and "grows-1: WRONG" in said and "grows, longest" not in said


@pytest.mark.parametrize("kind, steps, why", [
    ("CONTROL-stays", GREW, "the second Linux took the memory, or was protected"),
    ("grows", STAYED, "the memory was not taken, or not to the end"),
    ("grows", "812 ms: checked\nNOT PROTECTED: the list lacks a block\nloaded ends with 1\n", "the memory was not taken, or not to the end"),
    ("grows", "2485 ms 845 ms: checked\nloaded ends with 1\n", "the memory was not taken, or not to the end"),
])
def test_each_kind_has_to_be_what_it_is_called(run, kind, steps, why):
    folders = {one: crash(run, one) for one in KINDS}
    (folders[kind] / "steps.txt").write_text(steps)
    code, said = sums(run)
    assert code == 1 and f"{kind}-1: WRONG, {why}" in said, said


@pytest.mark.parametrize("there, away", [KINDS, KINDS[::-1]])
def test_one_kind_alone_compares_nothing(run, there, away):
    crash(run, there)
    code, said = sums(run)
    assert code == 1 and f"{away}-1: WRONG" in said, said


def test_every_round_has_to_be_there(run):
    [crash(run, kind) for kind in KINDS]
    (run / "rounds").write_text("2\n")
    code, said = sums(run)
    assert code == 1 and "grows-2: WRONG" in said, said


def test_a_machine_that_is_not_among_those_that_were_made(run):
    [crash(run, kind) for kind in KINDS]
    (run / "machines").write_text("3\n")
    code, said = sums(run)
    assert code == 1 and "grows-1: WRONG" in said, said


@pytest.mark.parametrize("stood, why", [
    ({"0": [], "1": []}, "processor 0 of machine 1 did not stand still at the crash"),
    # It stood still, but not when the crash was asked for.
    ({"0": [(110.0, 2400.0)], "1": [(110.0, 2400.0)]}, "processor 0 of machine 1 did not stand still at the crash"),
    ({"0": [(100.1, 2400.0)]}, "machine 1 told of 1 processors"),
])
def test_a_machine_that_saw_no_crash_is_no_number(run, stood, why):
    one = crash(run, "grows")
    crash(run, "CONTROL-stays")
    (one / "stood-1.json").write_text(json.dumps(dict(told_at=1030.0, now=130.0, stood=stood)))
    code, said = sums(run)
    assert code == 1 and why in said, said


def test_the_help_says_that_the_server_loses_every_machine():
    script = SUMS.parent.parent / "waits.sh"
    away = script.read_text(encoding="utf-8").split("\naway() {")[1].split("\n}")[0]
    assert "vx machine list --json" in away and "--disks all" in away  # not the machines of these rounds alone
    said = subprocess.run(["bash", script], capture_output=True, text=True, encoding="utf-8")
    assert said.returncode == 2 and "removes every machine on that server with its disks" in " ".join(said.stderr.split())
