"""The two seconds of silence, taken apart: the parts are the whole, a step that is missing or a clock that does not fit
is an error, and the page says what the files say."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

import two_seconds

ROOT = Path(__file__).resolve().parents[2]
SERIES = ROOT / "results/rented-2"
NEWER = ROOT / "results/rented-3"
ROUNDS = ("b-1", "b-2", "b-3")


@pytest.fixture
def copy(tmp_path):
    return Path(shutil.copytree(SERIES / "b-2", tmp_path / "b-2"))


def change(path, old, new):
    text = path.read_text(encoding="utf-8")
    assert len(re.findall(old, text, re.M)) >= 1, old
    path.write_text(re.sub(old, new, text, flags=re.M), encoding="utf-8")


def later(folder, ms):
    """The server's clock is off by so much."""
    def put(match):
        return f"{int(match[1]) + ms:>6} ms "
    change(folder / "kept.txt", r"^ *(\d+) ms ", put)
    change(folder / "kept.txt", r'"after_ms":(\d+)', lambda match: f'"after_ms":{int(match[1]) + ms}')


@pytest.mark.parametrize("series", (SERIES, NEWER))
def test_the_kept_table_is_what_the_files_say(series):
    run = subprocess.run([sys.executable, "-I", ROOT / "tests/rounds/two_seconds.py", series], capture_output=True, text=True)
    assert run.returncode == 0 and run.stdout == (series / "two-seconds.txt").read_text(), run.stderr


@pytest.mark.parametrize("name", [*(SERIES / name for name in ROUNDS), *(NEWER / f"e-{number}" for number in (1, 2, 3))], ids=lambda path: path.name)
def test_the_parts_are_the_silence_that_the_judges_found(name):
    found = two_seconds.look(name)
    judged, = (json.loads(line) for line in (name / "judged/rounds.jsonl").read_text().splitlines() if '"case":"panic"' in line)
    assert found["silence"] == judged["silence_ms"] and list(found["parts"]) == list(two_seconds.ROWS)
    exact = sum(least for part, (least, most) in found["parts"].items() if least == most)
    (stop, longest_stop), (answer, longest_answer) = found["parts"]["stop"], found["parts"]["answer"]
    assert stop + exact + longest_answer == longest_stop + exact + answer == found["silence"]


@pytest.mark.parametrize("words", two_seconds.STEPS.values())
def test_a_step_that_is_missing_is_an_error(copy, words):
    change(copy / "kept.txt", rf"^ *\d+ ms {words.format(machine='mch_29f25c2c8fa87ba867b5')}\n", "")
    with pytest.raises(two_seconds.Missing, match="0 times, not once"):
        two_seconds.look(copy)


def test_the_first_look_of_the_second_linux_is_missed_too(copy):
    change(copy / "kept.txt", '"after_ms":', '"after":')
    with pytest.raises(two_seconds.Missing, match="after_ms: 0 times"):
        two_seconds.look(copy)


def test_an_untouched_copy_reads_as_the_round_itself(copy):
    later(copy, 0)
    assert two_seconds.look(copy) == two_seconds.look(SERIES / "b-2")


@pytest.mark.parametrize("ms", (-60, 60))
def test_a_clock_of_the_server_that_is_off_does_not_fit_the_pings(copy, ms):
    later(copy, ms)
    with pytest.raises(two_seconds.Missing, match="the clocks do not fit"):
        two_seconds.look(copy)


def test_a_ping_that_was_lost_before_the_stop_does_not_bound_it():
    """In e-1 pings were lost while the machine still sent. A packet of it came 205 ms after the last answer."""
    least, most = two_seconds.look(NEWER / "e-1")["parts"]["stop"]
    assert (least, most) == (205, 252)


def test_another_silence_than_the_judges_is_an_error(copy):
    change(copy / "judged/rounds.jsonl", '"silence_ms":2029', '"silence_ms":2028')
    with pytest.raises(two_seconds.Missing, match="the judges say 2028"):
        two_seconds.look(copy)


def test_the_crashes_of_three_servers_do_not_have_the_steps():
    with pytest.raises(two_seconds.Missing, match="no round with a crash and the steps of its comeback"):
        two_seconds.main(ROOT / "results/three-59704e324")


def test_the_page_says_it():
    page = (ROOT / "docs/NUMBERS.md").read_text(encoding="utf-8")
    found = [two_seconds.look(SERIES / name) for name in ROUNDS]
    for part, what in two_seconds.ROWS.items():
        cells = " | ".join(two_seconds.shown(*one["parts"][part]) + " ms" for one in found)
        facts = ", ".join(f"rented-2-{name}-within-{part}" for name in ROUNDS)
        assert f"| {what[0].upper()}{what[1:]} | {cells} <!-- fact: {facts} --> |" in page
    whole = " | ".join(f"{one['silence']:,} ms" for one in found)
    assert f"| Together: the silence that the judges found | {whole} <!-- fact:" in page
