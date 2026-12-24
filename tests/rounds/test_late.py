"""A round of late.sh passes only if both ports went away and came back, and the late one was never answered wrongly."""

import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import late

BOOT = "0" * 36


def heard(**changed):
    """Both ports answer until 10, are silent, and answer again from 20 and from 40."""
    lines = []
    for port, back in (("1", 20), ("2", 40)):
        for at in range(5, 50):
            lines.append([port, f"{at}.0", "0.1", BOOT if at < 10 or at >= back else "silence"])
    for place, word in changed.items():
        port, at = place[1:].split("_")
        [line] = [line for line in lines if line[:2] == [port, f"{at}.0"]]
        line[3] = word
    return [" ".join(line) for line in lines]


def test_the_time_until_the_first_answer_counts_from_the_crash():
    wrong, answered = late.judge(heard(), 9.5, "1", "2")
    assert not wrong
    assert {name: round(after, 1) for name, after in answered.items()} == {"listed": 10.6, "late": 30.6}


def test_what_is_no_pass():
    refused = late.judge(heard(p2_30="refused"), 9.5, "1", "2")[0]
    assert refused == ["late: its callers heard refused"]
    assert late.judge(heard(p2_41="1" * 36), 9.5, "1", "2")[0] == [
        "2 starts of machines answered, and it had to be 1",
        "late: 2 starts of machines answered at this port",
    ]
    assert late.judge(heard(p2_49="silence"), 9.5, "1", "2")[0], "it went away again"
    assert late.judge([line.replace("silence", BOOT) for line in heard()], 9.5, "1", "2")[0], "it never was away"
    assert late.judge([line for line in heard() if line.startswith("1")], 9.5, "1", "2")[0], "nothing of the late one"
    assert late.judge([], 9.5, "1", "2")[0]


def test_a_port_that_leads_to_the_wrong_one_of_two_machines_is_no_pass():
    lines = [line.replace(BOOT, "1" * 36) if line.startswith("2") else line for line in heard()]
    assert not late.judge(lines, 9.5, "1", "2", machines=2)[0]
    assert late.judge(lines, 9.5, "1", "2")[0], "one port of one machine led elsewhere all the time"
    assert late.judge(heard(), 9.5, "1", "2", machines=2)[0], "both ports lead to the same machine"
    astray = [line.replace("1" * 36, BOOT) if line.startswith("2 45") else line for line in lines]
    assert late.judge(astray, 9.5, "1", "2", machines=2)[0] == ["late: 2 starts of machines answered at this port"]


def test_the_number_is_of_rounds_that_passed(tmp_path):
    for name, lines in (("one", heard()), ("two", heard(p2_30="refused"))):
        folder = tmp_path / name
        folder.mkdir()
        (folder / "round.txt").write_text("port 1 is in the list, and PLANTED: port 2 is not\n")
        (folder / "crash.txt").write_text("crash 9.5\n")
        (folder / "heard.txt").write_text("\n".join(lines))
    one = late.fact("abc", [tmp_path / "one"])
    assert (one["value"], one["worst"], one["n"], one["commit"]) == (20.0, 20.0, 1, "abc")
    with pytest.raises(SystemExit):
        late.fact("abc", [tmp_path / "one", tmp_path / "two"])
