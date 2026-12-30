#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The programs of tests/virtax-suite on two small runs that are made up here: judge.py has to see each fault that is planted in one of them."""
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys

import pytest

HERE = Path(__file__).resolve().parents[1] / "virtax-suite"


def program(name):
    spec = importlib.util.spec_from_file_location(f"virtax_suite_{name}", HERE / f"{name}.py")
    its = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(its)
    return its


BOOT = "0d9f7c1e-1111-4222-8333-444455556666"
PROGRAMS = {("virtax-a", "lib", "a"): ["one", "two", "three"], ("virtax-b", "test", "b"): ["four", "five", "six"]}
TESTS = {(*program, test) for program, tests in PROGRAMS.items() for test in tests}


def lines(boot=BOOT):
    """What the machine wrote, a line every second from second 10 on."""
    said = [f"== start {boot} 0123456789abcdef 100"]
    for program, tests in PROGRAMS.items():
        name = " ".join(program)
        said += [f"== run {name}", "", f"running {len(tests) + 1} tests", *(f"test {test} ... ok" for test in tests), "test old ... ignored", "",
                 f"test result: ok. {len(tests)} passed; 0 failed; 1 ignored; 0 measured; 0 filtered out; finished in 3.00s", "", f"== over {name} exit 0 after 9.0 s"]
    said.append("== end 2 programs, 0 of them did not end with 0")
    return [f"{at}.000 {line}" for at, line in enumerate(said, 10)]


def write(folder, said, panics=(), came=None):
    """`panics` are given in the machine's seconds. The clock outside is 1,000 s ahead."""
    folder.mkdir()
    (folder / "run.txt").write_text("\n".join(said) + "\n")
    (folder / "viewed.txt").write_text("".join(f"{int((float(line.split(' ', 1)[0]) + 1000) * 1e9)} {line}\n" for line in (said if came is None else came)))
    (folder / "panics.txt").write_text("".join(f"{int((at + 1000) * 1e9) - 5} {int((at + 1000) * 1e9)} A\n" for at in panics))
    return folder


def at(said, words):
    return next(number for number, line in enumerate(said) if words in line)


def asked(tmp_path, change=lambda said: said, panics=(14.5, 25.5), crashes=2, plain_panics=(), came=None, plain_change=lambda said: said):
    plain = write(tmp_path / "plain", plain_change(lines()), plain_panics)
    said = change(lines("77777777-1111-4222-8333-444455556666"))
    crashed = write(tmp_path / "crashed", said, panics, came(said) if came else None)
    tests = tmp_path / "tests.tsv"
    tests.write_text("# a list\n" + "".join("\t".join(key) + "\n" for key in sorted(TESTS)))
    done = subprocess.run([sys.executable, "-I", str(HERE / "judge.py"), str(plain), str(crashed), "--tests", str(tests), "--crashes", str(crashes)],
                          capture_output=True, text=True)
    return done.returncode, done.stdout


def test_two_runs_that_came_to_the_same_end_are_the_same(tmp_path):
    code, said = asked(tmp_path)
    assert code == 0, said
    assert "SAME: the 6 tests of the list passed in both runs" in said
    assert "It met virtax-a lib a, and 2 of its tests ended after it" in said


def replaced(old, new):
    def change(said):
        assert any(old in line for line in said)
        return [line.replace(old, new) for line in said]
    return change


def without(words):
    return lambda said: said[:at(said, words)] + said[at(said, words) + 1:]


def twice(words):
    return lambda said: said[:at(said, words)] + [said[at(said, words)]] + said[at(said, words):]


@pytest.mark.parametrize("change, says", [
    (replaced("test five ... ok", "test five ... FAILED"), "five: FAILED"),
    (without("test five"), "five: did not run"),
    (twice("test five"), "came to an end 2 times"),
    (replaced("test five ... ok", "test seven ... ok"), "seven is not in the list"),
    (replaced("exit 0 after", "exit 101 after"), "ended with 101"),
    (twice("== start"), "2 starts of the machine or of its program"),
    (without("== end"), "0 ends of the run"),
    (twice("== run virtax-b"), "began 2 times"),
    (without("== over virtax-b"), "was not over"),
    (replaced("3 passed", "4 passed"), "its lines have"),
    (without("test result"), "has no last line"),
])
def test_a_fault_in_what_the_machine_wrote_is_seen(tmp_path, change, says):
    code, said = asked(tmp_path, change)
    assert (code, "NOT THE SAME" in said) == (1, True), said
    assert says in said


@pytest.mark.parametrize("more, says", [
    (dict(panics=(14.5,)), "1 panics, not 2"),
    (dict(panics=(10.5, 25.5)), "panic 1 did not come while the tests ran"),
    (dict(panics=(14.5, 40.5)), "panic 2 did not come while the tests ran"),
    (dict(panics=(14.5, 28.5)), "no test came to its end after the last panic"),
    (dict(panics=(9.5, 25.5)), "panic 1 did not come while the tests ran"),
    (dict(plain_panics=(14.5,)), "the run without a crash had 1"),
    (dict(came=lambda said: said[:5] + said[6:]), "is not what the machine wrote"),
    (dict(plain_change=replaced("test two ... ok", "test two ... FAILED")), "without a crash: virtax-a lib a two: FAILED"),
])
def test_a_fault_beside_the_tests_is_seen(tmp_path, more, says):
    code, said = asked(tmp_path, **more)
    assert (code, "NOT THE SAME" in said) == (1, True), said
    assert says in said


def among(said):
    """A test that logs between its name and its end, and one that starts the program once more for itself."""
    four, five = at(said, "test four"), at(said, "test five")
    second = said[five].split(" ", 1)[0]
    return [*said[:four], said[four].replace("ok", "2026-12-28 INFO a line of its log\x0cand more of it\x1e"), f"{second} ok", f"{second} running 1 test", said[five], f"{second} ",
            f"{second} test result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 3 filtered out; finished in 0.10s", *said[five:]]


def test_what_a_test_writes_in_between_changes_nothing(tmp_path):
    code, said = asked(tmp_path, among)
    assert code == 0, said


def test_a_test_that_started_its_program_once_more_is_counted_once(tmp_path):
    said = among(lines())
    first = at(said, "test five")
    clock, words = said[first].split(" ", 1)
    said[first] = f"{float(clock) - 0.5:.3f} {words}"
    # One panic between the two ends of "five", and one after both, when all six tests are over.
    folder = write(tmp_path / "crashed", said, (float(clock) - 0.3, float(clock) + 2.5))
    one = dict(panic_utc="06:00:00", processor=0, of=4, silent_ms=1, listener_silent_ms=1, after_panic_ms=dict(protected=1))
    (folder / "rounds.jsonl").write_text(2 * (json.dumps(one) + "\n"))
    for name, counts in ("page", ["4", "7"]), ("once", ["3", "6"]):
        done = subprocess.run([sys.executable, "-I", str(HERE / f"{name}.py"), str(folder)], capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
        assert [row.split(" | ")[4] for row in done.stdout.splitlines()[2:]] == counts, name


def test_a_test_that_failed_when_it_started_the_program_once_more_is_seen(tmp_path):
    def change(said):
        said = among(said)
        first = at(said, "test five")
        return said[:first] + [said[first].replace("ok", "FAILED")] + said[first + 1:]
    code, said = asked(tmp_path, change)
    assert code == 1 and "five: FAILED ok" in said, said


def test_a_file_that_is_missing_is_no_answer(tmp_path):
    asked(tmp_path)
    (tmp_path / "crashed/run.txt").unlink()
    done = subprocess.run([sys.executable, "-I", str(HERE / "judge.py"), str(tmp_path / "plain"), str(tmp_path / "crashed"),
                           "--tests", str(tmp_path / "tests.tsv"), "--crashes", "2"], capture_output=True, text=True)
    assert done.returncode == 2 and "cannot be read" in done.stdout


def test_the_moments_come_from_the_signature_alone():
    seed = program("seed")
    # Round 1000 of drand's quicknet, as two of its servers hand it out.
    signature = "b44679b9a59af2ec876b1a6b1ad52ea9b1615fc3982b19576350f93447cb1125e342b73a8dd2bacbe47e4b6b63ed5e39"
    assert seed.seed(signature) == 533664733
    its = seed.moments(533664733, 5, (240, 420), 4)
    assert its == seed.moments(533664733, 5, (240, 420), 4) and its != seed.moments(533664734, 5, (240, 420), 4)
    assert all(240 <= pause <= 420 and processor in range(4) for pause, processor in its)


def made(tmp_path, *folders, also=""):
    """What make_list.py makes of these runs."""
    programs = tmp_path / "programs.tsv"
    programs.write_text("".join("\t".join((*program, "/a", "/a/program")) + "\n" for program in PROGRAMS))
    (tmp_path / "also.tsv").write_text(also)
    done = subprocess.run([sys.executable, "-I", str(HERE / "make_list.py"), str(programs), str(tmp_path / "lists"), *map(str, folders),
                           "--also", str(tmp_path / "also.tsv")], capture_output=True, text=True)
    assert done.returncode == 0, done.stderr
    return {name: (tmp_path / "lists" / f"{name}.tsv").read_text().splitlines() for name in ("tests", "left-out", "programs")}


def test_only_a_failure_without_a_crash_takes_a_test_off_the_list(tmp_path):
    failed = replaced("test five ... ok", "test five ... FAILED")(replaced("test two ... ok", "test two ... FAILED")(lines()))
    # "two" fails in second 15 and "five" in second 26.
    plain, crashed = write(tmp_path / "plain", lines()), write(tmp_path / "crashed", failed, (20.5,))
    its = made(tmp_path, plain, crashed, also="virtax-b\ttest\tb\tsix\tit was late\n")
    assert [line.split("\t")[3] for line in its["tests"]] == ["one", "three", "five", "four"]
    assert [line.split("\t")[3:5] for line in its["left-out"]] == [["two", "1 of 2"], ["six", "0 of 1"]]
    assert [line.split("\t")[5:] for line in its["programs"]] == [["--exact", "--skip", "two"], ["--exact", "--skip", "six"]]


RESULTS = HERE.parents[1] / "results/virtax-suite"
PLAN = "afd3a38ef7b528351610c6d4b2a93b2d9665b095b92e96454a812e097db63527"  # of plan.txt as it was public before the first run
SECOND = "7eb915d623c66633b255c4a0dbb1bc591c0df8e296e6abb389aa357fa5d76957"  # and of plan-2.txt, before the first run of the second pair


def said_by(*words):
    done = subprocess.run([sys.executable, "-I", *map(str, words)], capture_output=True, text=True, cwd=HERE.parents[1])
    return done.returncode, done.stdout


def test_the_plan_and_its_files_are_the_ones_from_before_the_runs():
    text = (RESULTS / "plan.txt").read_bytes()
    assert hashlib.sha256(text).hexdigest() == PLAN
    assert hashlib.sha256((RESULTS / "plan-2.txt").read_bytes()).hexdigest() == SECOND
    named = dict(reversed(line.split()) for line in text.decode().splitlines() if re.fullmatch(r"  [0-9a-f]{64}  (tests|results)/virtax-suite/\S+", line))
    assert len(named) == 17
    changed = [name for name, its in named.items() if hashlib.sha256((HERE.parents[1] / name).read_bytes()).hexdigest() != its]
    assert not changed


@pytest.mark.parametrize("name, due, plan, words, runs", [
    ("seed.txt", "2026-12-28 13:30:00", "plan.txt", "The round is {}, due at 13:30:00 UTC", ("crashes", "plain", "control")),
    ("seed-2.txt", "2026-12-29 05:30:00", "plan-2.txt", "with a new round: {}, due at 05:30:00 UTC on 29 December 2026", ("crashes-2", "plain-2")),
])
def test_the_moments_are_those_of_the_round_that_the_plan_names(name, due, plan, words, runs):
    seed = program("seed")
    number, signature, its = re.fullmatch(rf"round (\d+), due {due} UTC\nsignature ([0-9a-f]{{96}})\nseed (\d+)\n", (RESULTS / name).read_text()).groups()
    assert words.format(number) in (RESULTS / plan).read_text()
    assert seed.seed(signature) == int(its)
    assert all(json.loads((RESULTS / run / "meta.json").read_text())["seed"] == int(its) for run in runs)
    rounds = [json.loads(row) for row in (RESULTS / runs[0] / "rounds.jsonl").read_text().splitlines()]
    drawn = seed.moments(int(its), 5, (240, 420), 4)
    assert len(rounds) == 5 and [one["processor"] for one in rounds] == [processor % one["of"] for (_, processor), one in zip(drawn, rounds)]
    assert json.loads((RESULTS / runs[0] / "meta.json").read_text())["pause"] == [240, 420]


def test_the_page_says_what_the_files_say():
    page = (RESULTS / "README.md").read_text()
    code, said = said_by("tests/virtax-suite/judge.py", RESULTS / "plain", RESULTS / "crashes", "--tests", RESULTS / "tests.tsv", "--crashes", 5)
    # The first pair came out so, and the page has to say it in its first lines.
    failed = "a_follower_that_stops_answering_while_the_leader_waits_is_brought_up_to_date_once_back"
    assert (code, said.splitlines()[-3:]) == (1, [f"  without a crash: virtax-cluster test answering {failed}: FAILED", "  without a crash: virtax-cluster test answering ended with 101",
                                                  "NOT THE SAME: 2 things are not as they have to be"])
    assert "without a crash: 4,702 tests ok in 243 programs, 1 failed" in said and "with crashes: 4,703 tests ok in 243 programs, 0 failed" in said
    first = page.split("**The second pair")[0]
    assert '**The first pair is by [its plan](plan.txt) "not the same".**' in first and "4,702 of the 4,703 passed" in first and failed in page
    assert "| tests that passed, of 4,703 | 4,703 | 4,702 | 4,703 | 4,703 |" in page
    # The second pair stands under it, as a second try.
    code, said = said_by("tests/virtax-suite/judge.py", RESULTS / "plain-2", RESULTS / "crashes-2", "--tests", RESULTS / "tests.tsv", "--crashes", 5)
    assert (code, said.splitlines()[-3:]) == (0, ["without a crash: 4,703 tests ok in 243 programs, 0 failed, 1 start, 0 panics of the server",
                                                  "with crashes: 4,703 tests ok in 243 programs, 0 failed, 1 start, 5 panics of the server",
                                                  "SAME: the 4,703 tests of the list passed in both runs"])
    assert '**The second pair is by [its plan](plan-2.txt) "the same".**' in page and "It is a second try at" in page
    for name, by_lines in ("crashes", []), ("crashes-2", ["3,582"]):
        code, table = said_by("tests/virtax-suite/once.py", RESULTS / name)
        assert code == 0 and table in page, name
        # Each count again, from the names alone, and where page.py, which counts lines, has another one.
        its = program("judge").Run(RESULTS / name)
        rows = [row.split(" | ") for row in table.splitlines()[2:]]
        assert [row[4] for row in rows] == [f"{len({test for clock, test, _ in its.ended if clock < panic}):,}" for panic in its.panics], name
        others = [row.split(" | ") for row in said_by("tests/virtax-suite/page.py", RESULTS / name)[1].splitlines()[2:]]
        assert [other[4] for row, other in zip(rows, others, strict=True) if row != other] == by_lines, name
        assert all(row[:4] + row[5:] == other[:4] + other[5:] for row, other in zip(rows, others)), name
    for name, verdict in ("crashes", 0), ("plain", 0), ("control", 1), ("crashes-2", 0), ("plain-2", 0):
        assert said_by("tests/hundred/count.py", RESULTS / name)[0] == verdict, name


def test_the_control_lost_the_machine_and_its_tests():
    its = program("judge").Run(RESULTS / "control")
    assert len(its.panics) == 1 and len({boot for boot, _ in its.starts}) == 1 and not its.ends
    wrote = program("judge").read(RESULTS / "control", "run.txt")
    assert len(re.findall(r" == start ", wrote)) == 2
