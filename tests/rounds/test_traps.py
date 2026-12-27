# SPDX-License-Identifier: Apache-2.0
"""What traps.py makes of the numbers. That it counts at all is shown by a planted loss in a machine (traps.sh)."""
import json
import subprocess
import sys
from pathlib import Path

import pytest

import traps

HERE = Path(__file__).resolve().parent


def raw(lost=(), processors=2, turns=100, ended=True):
    """What a machine says. `lost` has (processor, kind, turn, traps lost, of so many)."""
    lines = ["begin " + json.dumps({"processors": processors, "turns": turns})]
    for processor, kind, turn, away, of in lost:
        lines.append("lost " + json.dumps({"processor": processor, "kind": kind, "turn": turn, "lost": away, "of": of}))
    for processor in range(processors if ended else processors - 1):
        for kind in traps.KINDS:
            own = [away for at, which, _, away, _ in lost if (at, which) == (processor, kind)]
            lines.append("end " + json.dumps({"processor": processor, "kind": kind, "turns": turns, "with_loss": len(own),
                                              "lost": sum(own), "odd": 0}))
    return "\n".join(lines) + "\n"


def test_turns_are_counted_by_kind():
    said = traps.read(raw([(0, "busy", 3, 1, 91), (1, "busy", 7, 10, 91), (1, "quiet", 9, 2, 22)]))
    assert said == {"busy": {"turns": 200, "with_loss": 2, "bursts": 1}, "quiet": {"turns": 200, "with_loss": 1, "bursts": 0}}


@pytest.mark.parametrize("away, bursts", [(9, 0), (10, 1)])
def test_a_burst_is_more_than_a_tenth_of_the_turn(away, bursts):
    assert traps.read(raw([(0, "busy", 3, away, 91)]))["busy"]["bursts"] == bursts


@pytest.mark.parametrize("text, why", [
    ("", "nothing"),
    (raw(ended=False), "processor 1"),
    (raw([(0, "busy", 3, 1, 91)]).replace('"with_loss": 1', '"with_loss": 2'), "2 turns with a loss and names 1"),
    (raw(turns=100).replace('"kind": "quiet", "turns": 100', '"kind": "quiet", "turns": 99'), "99 of 100"),
])
def test_what_is_not_whole_is_refused(text, why):
    with pytest.raises(ValueError, match=why):
        traps.read(text)


def test_the_chance_of_a_difference():
    # The largest two of four are dealt to the first side in 1 of 6 ways.
    assert traps.compared([3, 4], [1, 2])[0] == pytest.approx(1 / 6)
    assert traps.compared([1, 2], [3, 4])[0] == traps.compared([0, 0], [0, 0])[0] == 1


def test_between_what_the_difference_lies():
    ours, others = [21, 22, 23, 24, 25, 26], [1, 2, 3, 4, 5, 6]
    _, least, most = traps.compared(ours, others)
    assert 15 < least < 20 < most < 25
    # A difference inside is not called one once it is taken away, at 2.5 of 100 on either side, and one outside is.
    for away, called in ((least + 0.1, False), (most - 0.1, False), (least - 0.1, True), (most + 0.1, True)):
        left = [one - away for one in ours]
        assert (min(traps.compared(left, others)[0], traps.compared(others, left)[0]) <= 0.026) == called, away


def test_many_runs_are_dealt_by_chance():
    alike = [1.0, 2.0] * 10
    by_chance, least, most = traps.compared(alike, alike)
    assert by_chance == pytest.approx(0.6, abs=0.05) and -0.5 < least < 0 < most < 0.5
    assert traps.compared([number + 20 for number in range(20)], list(range(20)))[0] < 0.001


def losing(turns):
    return raw([(0, "busy", turn, 1, 91) for turn in range(turns)])


def summed(folder, ours, others):
    names = [[], []]
    for side, texts in enumerate((ours, others)):
        for number, text in enumerate(texts):
            file = folder / f"{side}-{number}.txt"
            file.write_text(text)
            names[side].append(file)
    return subprocess.run([sys.executable, "-I", HERE / "traps.py", "sum", *names[0], "--", *names[1]], capture_output=True, text=True)


@pytest.mark.parametrize("ours, others, code, says", [
    ([0] * 5, [0] * 5, 0, "busy turns with a loss: not more often"),
    ([6, 7, 8, 9, 10], [1, 2, 3, 4, 5], 1, "busy turns with a loss: MORE OFTEN"),
    # One bad run says nothing: the same build has such ones beside good ones.
    ([36, 1, 2, 1, 2], [1, 2, 1, 2, 1], 0, "busy turns with a loss: not more often"),
])
def test_runs_are_held_against_runs(tmp_path, ours, others, code, says):
    done = summed(tmp_path, map(losing, ours), map(losing, others))
    assert (done.returncode, says in done.stdout) == (code, True), done.stdout + done.stderr


@pytest.mark.parametrize("ours, says", [([losing(0)] * 4, "4 runs on a side"), ([losing(0)] * 4 + [raw(ended=False)], "processor 1")])
def test_what_is_too_little_gives_no_answer(tmp_path, ours, says):
    done = summed(tmp_path, ours, [losing(0)] * 5)
    assert done.returncode == 2 and "INCOMPLETE" in done.stdout and says in done.stdout, done.stdout + done.stderr


def across(folder, lost=(), stood=((40, 1000.2, 1002.4), (41, 1000.2, 1002.4)), **raw_words):
    """A machine whose server crashed in turn 40 of its processor 0 and turn 41 of its processor 1, at 1001."""
    file = folder / "traps.txt"
    text = raw(lost, turns=1000, **raw_words)
    for at, (turn, since, until) in enumerate(stood):
        text += "stood " + json.dumps({"processor": at, "turn": turn, "from": since, "to": until}) + "\n"
    file.write_text(text)
    return subprocess.run([sys.executable, "-I", HERE / "traps.py", "across", file, "1001"], capture_output=True, text=True)


@pytest.mark.parametrize("lost, code, says", [
    ([], 0, "RIGHT"),
    ([(0, "busy", 39, 5, 91)], 0, "missed before the crash: 1 turns"),
    ([(0, "busy", 40, 5, 91)], 1, "processor 0 missed 5 of 91 traps in busy turn 40"),
    ([(1, "quiet", 900, 1, 22)], 1, "processor 1 missed 1 of 22 traps in quiet turn 900"),
])
def test_what_is_missed_from_the_crash_on_is_wrong(tmp_path, lost, code, says):
    done = across(tmp_path, lost)
    assert (done.returncode, says in done.stdout) == (code, True), done.stdout + done.stderr


def test_a_miss_that_tells_its_time_is_given_it(tmp_path):
    text = across(tmp_path, [(1, "busy", 50, 5, 91)]) and (tmp_path / "traps.txt").read_text()
    (tmp_path / "timed.txt").write_text(text.replace('"of": 91}', '"of": 91, "at": 1002.65}'))
    done = subprocess.run([sys.executable, "-I", HERE / "traps.py", "across", tmp_path / "timed.txt", "1001"],
                          capture_output=True, text=True)
    assert "WRONG processor 1 missed 5 of 91 traps 250 ms after the comeback in busy turn 50\n" in done.stdout, done.stdout + done.stderr


def paused(at, early=0, later=0, pauses=120, missing=0, ended=True, ran=((0, 100, 0, 9000), (0, 120, 0, 9100)), planted=0, every=1):
    """A machine that was stopped every 3 s for 1.3 s, and missed something soon after so many of these, and so often else."""
    lines = ["begin " + json.dumps({"processors": 2, "turns": 9000, "planted": planted, "kernel": "7"})]
    for one in range(2):
        for number in range(pauses - (missing if one else 0)):
            lines.append("paused " + json.dumps({"processor": one, "turn": 50 * number + 9, "from": 3 * number, "to": 3 * number + 1.3}))
    # On both processors, and still one pause each.
    lost = [(one, 3 * number + 1.3 + (.4 if number else -.005), 50 * number + (30 if number else 9))
            for number in range(every - 1, early * every, every) for one in range(2)]
    lost += [(1, 3 * number + 1.3 + .42, 50 * number + 35) for number in range(later)]
    lines += ["lost " + json.dumps({"processor": one, "kind": "busy", "turn": turn, "lost": 1, "of": 91, "at": when}) for one, when, turn in lost]
    for one in range(2):
        own = sum(at_one == one for at_one, _, _ in lost)
        lines += ["end " + json.dumps({"processor": one, "kind": kind, "turns": 9000 if ended else 8999, "with_loss": own * (kind == "busy"),
                                       "lost": own * (kind == "busy"), "odd": 0}) for kind in ("busy", "quiet")]
    file = at / "paused.txt"
    file.write_text("\n".join(lines) + "\n")
    # Of the server: on which of its processors each one of the machine ran last, and for how long until then.
    (at / "ran.txt").write_text("".join(f"{when} virtax-cpu-{one} {row[at_end]} {row[at_end + 1]}\n"
                                        for at_end, when in ((0, "begin"), (2, "end")) for one, row in enumerate(ran)))
    return subprocess.run([sys.executable, "-I", HERE / "traps.py", "paused", file, at / "ran.txt"], capture_output=True, text=True)


@pytest.mark.parametrize("words, code, says", [
    ({"early": 4}, 0, "YES 4 of 120 pauses had a loss within 407 ms, and 4 are enough"),
    ({"early": 3, "later": 5}, 0, "OPEN 3 of 120 pauses had a loss within 407 ms, and other turns 5 times"),
    ({"early": 0, "later": 5}, 0, "NO none of 120 pauses had a loss within 407 ms, and other turns 5 times"),
    ({"pauses": 119}, 2, "processor 0 tells of 119 pauses, and it takes 120"),
    ({"missing": 1}, 2, "processor 1 tells of 119 pauses, and it takes 120"),
    ({"ended": False}, 2, "processor 0 made 8999 of 9000 turns"),
    # One of them had a processor of the server for itself, at the beginning, at the end or both times.
    ({"early": 4, "ran": ((0, 100, 0, 9000), (1, 120, 0, 9100))}, 2, "the machine's processors did not share one"),
    ({"ran": ((0, 100, 1, 9000), (0, 120, 0, 9100))}, 2, "the machine's processors did not share one"),
    ({"ran": ((0, 100, 0, 9000), (1, 120, 1, 9100))}, 2, "the machine's processors did not share one"),
    ({"ran": ((0, 100, 0, 9000), (0, 120, 0, 120))}, 2, "virtax-cpu-1 did not run"),
    ({"ran": ((0, 100, 0, 9000),)}, 2, "1 of the machine's 2 processors were seen on the server"),
    # A write was left out on purpose after each 30th pause. That is a control and never an answer.
    ({"early": 4, "every": 30, "planted": "after 30"}, 0, "PLANTED and seen: 4 of 4 pauses, and other turns 0 times"),
    ({"early": 3, "every": 30, "planted": "after 30"}, 1, "PLANTED and NOT SEEN as it was: 3 of 4 pauses, and other turns 0 times"),
    ({"early": 4, "every": 29, "planted": "after 30"}, 1, "PLANTED and NOT SEEN as it was: 0 of 4 pauses, 4 others, and other turns 0 times"),
    ({"early": 4, "every": 30, "later": 2, "planted": "after 30"}, 0, "PLANTED and seen: 4 of 4 pauses, and other turns 2 times"),
])
def test_what_a_pause_alone_does(tmp_path, words, code, says):
    done = paused(tmp_path, **words)
    assert (done.returncode, says in done.stdout) == (code, True), done.stdout + done.stderr


@pytest.mark.parametrize("name", ["paused-2", "paused-planted"])
def test_the_rounds_on_record_say_what_stands_beside_them(name):
    folder = HERE.parents[1] / "results/traps-below" / name
    done = subprocess.run([sys.executable, "-I", HERE / "traps.py", "paused", folder / "traps.txt", folder / "ran.txt"],
                          capture_output=True, text=True)
    assert (done.returncode, done.stdout) == (0, (folder / "said.txt").read_text()), done.stdout + done.stderr


@pytest.mark.parametrize("words, says", [
    ({"ended": False}, "processor 1 did not come to its end"),
    ({"stood": [(40, 1000.2, 1002.4)]}, "processor 1 does not say when it stood still"),
    # Its longest standstill was another time than the crash.
    ({"stood": [(40, 1000.2, 1002.4), (41, 1003.0, 1003.1)]}, "processor 1 stood still from 1003.0 to 1003.1"),
    ({"stood": [(40, 1000.2, 1002.4), (500, 1000.2, 1002.4)]}, "processor 1 made 500 turns after the crash"),
    # It stood still at the time of the crash, and no longer than a machine does on any day.
    ({"stood": [(40, 1000.2, 1002.4), (41, 1000.99, 1001.02)]}, "no crash seen at the crash: processor 1 stood still for only 0.030 s"),
    ({"stood": [(40, 1000.1, 1001.09), (41, 1000.2, 1002.4)]}, "no crash seen at the crash: processor 0 stood still for only 0.990 s"),
])
def test_a_crash_that_the_machine_does_not_show_gives_no_answer(tmp_path, words, says):
    done = across(tmp_path, **words)
    assert done.returncode == 2 and "INCOMPLETE" in done.stdout and says in done.stdout, done.stdout + done.stderr


COUNTED = sorted(path for name in ("rented-traps-1/across-*", "rented-traps-2/eight")
                 for path in (HERE.parents[1] / "results").glob(f"{name}/machines/*/traps.txt"))


@pytest.mark.parametrize("file", COUNTED, ids=[f"{path.parts[-4]}-{path.parts[-2]}" for path in COUNTED])
def test_a_machine_of_the_counted_crashes_shows_the_crash_and_a_copy_without_it_is_refused(tmp_path, file):
    """The second Linux wrote whole seconds. Here it is the one that lies in the standstill of both processors."""
    lines = file.read_text().splitlines()
    stood = [json.loads(line[6:]) for line in lines if line.startswith("stood ")]
    second = int(max(one["from"] for one in stood)) + 1
    assert second <= min(one["to"] for one in stood)

    def said(change=lambda line: line):
        copy = tmp_path / "traps.txt"
        copy.write_text("".join(f"{line}\n" for line in map(change, lines) if line))
        done = subprocess.run([sys.executable, "-I", HERE / "traps.py", "across", copy, str(second)], capture_output=True, text=True)
        return done.returncode, done.stdout

    def short(line):
        return "stood " + json.dumps(json.loads(line[6:]) | {"from": second - .01, "to": second + .02}) if line.startswith("stood ") else line
    # In across-planted four writes were left out on purpose, in the last machine.
    assert said() == (int("WRONG" in (said_then := (file.parent / "said.txt").read_text())), said_then)
    code, words = said(short)
    assert code == 2 and "INCOMPLETE" in words and "no crash seen at the crash" in words and "RIGHT" not in words
    code, words = said(lambda line: "" if line.startswith("end ") else line)  # Its file ends right after the crash.
    assert code == 2 and "INCOMPLETE" in words and "RIGHT" not in words
