"""signal/judge.py: a question that only the next one brought up must not pass for one that the machine saw by itself."""
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

HERE = Path(__file__).parent
PLANTED = 'Kernel panic - not syncing: planted: processor 1 has a machine\'s at "ring", eventfd_signal_mask+0x0, for the 1th time\n'


def folder(to, late, console=PLANTED, crash_answered=None, boot="b", unanswered=0, longest=(4.0, 11.0), where="place ring\n", before=0.05):
    """late: what the answers after the crash say of when each question came in"""
    said = [{"asked": 1}, {"answer": {"q": 1, "now": 5.0, "came": {"1": 5.0}, "longest": [before, 3.0], "boot": "a"}}, {"asked": 1000}]
    if crash_answered:
        said.append({"answer": {"q": 1000, "now": crash_answered, "came": {"1000": crash_answered}, "longest": [0.05, 3.0], "boot": "a"}})
    said.append({"asked": 1001})
    said += [{"answer": {"q": 1001 + i, "now": 45.0 + i, "came": came, "longest": longest, "boot": boot}} for i, came in enumerate(late)]
    said += [{"asked": 1001 + i} for i in range(1, len(late) + unanswered)]
    (to / "asked.jsonl").write_text("".join(json.dumps({"at": 0.0} | row) + "\n" for row in said))
    (to / "question.txt").write_text("1000\n")
    (to / "console.txt").write_text(console)
    (to / "where.txt").write_text(where)
    return to


def judged(to):
    ended = subprocess.run([sys.executable, "-I", HERE / "signal" / "judge.py", to], capture_output=True, text=True, check=False)
    return ended.returncode, ended.stdout.split("|")[1]


def why(to):
    return subprocess.run([sys.executable, "-I", HERE / "signal" / "judge.py", to], capture_output=True, text=True, check=False).stdout.split("|")[2]


@pytest.mark.parametrize(("late", "word", "code"), [
    ([{"1": 5.0, "1000": 11.1, "1001": 45.0}], "SEEN BY ITSELF", 0),
    ([{"1": 5.0, "1000": 45.0, "1001": 45.001}], "ONLY WITH THE NEXT", 1),
    ([{"1": 5.0, "1001": 45.0}, {"1": 5.0, "1001": 45.0, "1002": 46.0}], "NEVER SEEN", 1),
    ([], "NO ANSWER", 1),
])
def test_what_the_machine_says_decides(tmp_path, late, word, code):
    assert judged(folder(tmp_path, late, boot="a")) == (code, word)


def test_the_answer_to_the_question_of_the_crash_may_come_after_it(tmp_path):
    """The machine answers it when it sees it. That is before the first new question when it sees it by itself."""
    assert judged(folder(tmp_path, [{"1000": 11.0, "1001": 45.0}], crash_answered=11.0, boot="a")) == (0, "SEEN BY ITSELF")


def test_an_answer_says_only_the_last_ones_that_came(tmp_path):
    assert judged(folder(tmp_path, [{"1000": 45.0, "1001": 45.001}, {"1002": 46.0}], boot="a")) == (1, "ONLY WITH THE NEXT")


def test_an_answer_fits_into_one_packet():
    """The test is made for answers of one packet. With a longer one a machine that is well looked silent to it."""
    guest = (HERE / "signal" / "guest.py").read_text().split("threading.Thread")[0]
    longest = guest + """
longest[:] = 1 / 3, 1e6 / 3
came.update((number, 1e6 / 3) for number in range(1000, 2000))
print(len(answer(1999, 1e6 / 3, "011f784f-90be-4f6e-9012-909db47add16")))"""
    assert int(subprocess.run([sys.executable, "-I", "-c", longest], capture_output=True, text=True, check=True).stdout) < 1400


@pytest.mark.parametrize(("unanswered", "word", "code"), [(3, "SEEN BY ITSELF", 0), (30, "SEEN BY ITSELF, THEN SILENT", 1)])
def test_a_machine_that_falls_silent_later_is_no_pass(tmp_path, unanswered, word, code):
    late = [{"1": 5.0, "1000": 11.1, "1001": 45.0}]
    assert judged(folder(tmp_path, late, boot="a", unanswered=unanswered)) == (code, word)


def test_another_start_of_the_machine_is_no_answer(tmp_path):
    assert judged(folder(tmp_path, [{"1001": 45.0}])) == (1, "NO ANSWER")


def test_another_start_after_some_answers_is_not_the_same_machine(tmp_path):
    to = folder(tmp_path, [{"1000": 11.1, "1001": 45.0}], boot="a")
    with open(to / "asked.jsonl", "a") as out:
        out.write(json.dumps({"at": 0.0, "answer": {"q": 1002, "now": 3.0, "came": {"1002": 3.0}, "longest": [0.1, 1.0], "boot": "b"}}) + "\n")
    assert judged(to) == (1, "NO ANSWER")


@pytest.mark.parametrize("wrong", [
    {"console": 'planted: a machine\'s processor came to "ring" 0 times, not 1\n'},
    {"console": "Kernel panic - not syncing: something else\n"},
    {"crash_answered": 6.0},
    {"longest": (0.1, 11.0)},
    {"where": "side ours place word tests 1\n"},
    {"where": "place ring\nplace word\n"},
    {"where": ""},
    {"before": 2.0},
])
def test_a_crash_elsewhere_is_no_round(tmp_path, wrong):
    assert judged(folder(tmp_path, [{"1000": 11.1, "1001": 45.0}], boot="a", **wrong)) == (2, "NO ROUND")


@pytest.mark.parametrize("came", [6.0, 7.03])
def test_a_question_that_came_before_the_crash_is_no_round(tmp_path, came):
    """Its answer was lost with the server, so only the time says it. The pause is counted from up to 0.05 s before the crash."""
    to = folder(tmp_path, [{"1000": came, "1001": 45.0}], boot="a")
    assert (judged(to), why(to).split(",")[0]) == ((2, "NO ROUND"), "the question of the crash had come in before it")


@pytest.mark.parametrize(("came", "told"), [(10.998, False), (11.9, False), (12.1, True)])
def test_a_late_question_keeps_its_word_and_is_told(tmp_path, came, told):
    """Somebody else's packet may have woken the card."""
    to = folder(tmp_path, [{"1000": came, "1001": 45.0}], boot="a")
    assert (judged(to), "MORE THAN A SECOND AFTER THE PAUSE" in why(to)) == ((0, "SEEN BY ITSELF"), told)


def test_another_start_that_answers_the_question_of_the_crash_is_not_the_same_machine(tmp_path):
    to = folder(tmp_path, [{"1000": 11.1, "1001": 45.0}], boot="a")
    with open(to / "asked.jsonl", "a") as out:
        out.write(json.dumps({"at": 0.0, "answer": {"q": 1000, "now": 9.5, "came": {"1000": 9.5}, "longest": [0.1, 1.0], "boot": "b"}}) + "\n")
    assert judged(to) == (1, "NO ANSWER")


def test_the_places_are_five_functions():
    lines = (HERE / "signal" / "places").read_text().splitlines()
    assert [re.split(r"  +| ", line)[0] for line in lines if line and line[0] != "#"] == ["ring", "word", "read", "apic", "waits"]


RECORDED = HERE.parents[1] / "results" / "signal"
WORDS = {"saw it by itself": "SEEN BY ITSELF", "saw it only when the next packet came": "ONLY WITH THE NEXT", "never saw it": "NEVER SEEN"}


def verdicts(results):
    rounds = sorted(path for path in results.iterdir() if path.is_dir())
    said = subprocess.run([sys.executable, "-I", HERE / "signal" / "judge.py", *rounds], capture_output=True, text=True, check=False)
    assert not said.stderr
    return said.stdout


def test_the_recorded_rounds_are_judged_again():
    """One round for each place and side, played as its name says, and the table of the README has the same words."""
    said = verdicts(RECORDED)
    assert said == (RECORDED / "verdicts.txt").read_text()
    played = {}
    for line in said.splitlines():
        name, word, _ = line.split("|", 2)
        side, place = name.split("-")[2:]
        assert (RECORDED / name / "where.txt").read_text().startswith(f"side {side} place {place} ")
        assert (place, side) not in played
        played[place, side] = word
    rows = [re.split(r" *\| *", line.strip("| ")) for line in (RECORDED / "README.md").read_text().splitlines() if line.startswith("| `")]
    assert played == {(place.strip("`"), side): WORDS[word] for place, _, *both in rows for side, word in zip(("ours", "control"), both, strict=True)}
    assert len(played) == 10


def test_one_changed_line_of_a_recorded_round_is_seen(tmp_path):
    """The machine of this round says 40 s later that the packet of the crash came in."""
    for name in ("s6-1-ours-word", "s6-3-ours-read"):
        shutil.copytree(RECORDED / name, tmp_path / name)
    kept = "".join(line for line in (RECORDED / "verdicts.txt").read_text().splitlines(keepends=True) if line.startswith(("s6-1", "s6-3")))
    assert verdicts(tmp_path) == kept
    rows = [json.loads(line) for line in (tmp_path / "s6-1-ours-word" / "asked.jsonl").read_text().splitlines()]
    crash = (tmp_path / "s6-1-ours-word" / "question.txt").read_text().strip()
    for row in rows:
        if crash in row.get("answer", {}).get("came", {}):
            row["answer"]["came"][crash] += 40
    (tmp_path / "s6-1-ours-word" / "asked.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
    assert verdicts(tmp_path).splitlines()[0].startswith("s6-1-ours-word|ONLY WITH THE NEXT|")
