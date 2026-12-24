"""Rows of crashes on loopback, with the server played by stand.py. They show what row.py says, and nothing of a real one."""
import json
import shutil

import pytest

from conftest import change, play
import faults
import ready
import record
import row
import run

LIVES = dict(away=1, takeover=True, lingers=0.1, boots=2, rearms=0.2)


def connect(root, **counts):
    """The old connection as often.py writes it down: one long wait in each crash, and the counts."""
    looks = record.rows(root / "looks.jsonl")
    lines = [dict(sent=seen["at"] + 0.4, took_ms=1200.0 + seen["round"]) for seen in looks[:-1]]
    lines.append(dict(asked=900, answered=900, boots=["b"], wrong=[], broke=None, longest_pause_here_ms=5.1) | counts)
    (root / "old-connection.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines))
    return root


@pytest.fixture(scope="session")
def three(tmp_path_factory):
    return connect(play(tmp_path_factory.mktemp("three"), 3, row=11, **LIVES))


@pytest.fixture
def again(three, tmp_path):
    return shutil.copytree(three, tmp_path / "again")


def said(root, checker):
    found = row.judge(root, checker)
    return found["verdict"], found["survived"], [tuple(reason) for reason in found["reasons"]]


def test_three_crashes_in_a_row(three, checker):
    found = row.judge(three, checker)
    assert (found["verdict"], found["survived"], found["reasons"], found["protected_at_the_end"]) == ("PASS", 3, [], True)
    for number, crash in enumerate(found["rounds"], 1):
        assert crash["longest_wait_ms"] == 1200 + number and crash["silence_ms"] >= 900
        assert (crash["cpus"], crash["memory_kb"], crash["micros"]) == (2, 2000000, 700000)


def test_one_seed_says_the_whole_row(three):
    trials = list(faults.in_a_row(faults.catalog(), 11, 3))
    assert trials == json.loads((three / "cases.json").read_text())
    assert len({trial["seed"] for trial in trials}) == 3 and [trial["round"] for trial in trials] == [1, 2, 3]
    assert trials[:2] == list(faults.in_a_row(faults.catalog(), 11, 2)) != list(faults.in_a_row(faults.catalog(), 12, 2))


def test_no_crash_without_protection(tmp_path, checker, monkeypatch, capsys):
    """The next Linux never gets a second one of its own. That ends the row, and it is no failure of a machine."""
    monkeypatch.setattr(ready, "READY", 1)
    root = connect(play(tmp_path, 3, row=11, **dict(LIVES, rearms=None)))
    assert "NOT PROTECTED: no second Linux is loaded yet" in capsys.readouterr().out
    assert not (root / "2-panic").exists() and len(record.rows(root / "looks.jsonl")) == 2
    assert said(root, checker) == ("INCOMPLETE", 1, [(2, "not_protected")])


def test_a_server_that_lied(tmp_path, checker):
    """It says that it is protected, and the crash starts it anew: the worst that a row can show."""
    def lies(rig):
        crash, played = rig.call, []

        def call(action, *args, **kind):
            if action == "crash":
                played.append(action)
                if len(played) == 2:
                    rig.takeover = False
                    rig.new = True
            return crash(action, *args, **kind)
        rig.call = call
    root = connect(play(tmp_path, 3, row=11, prepare=lies, recovery=5, **LIVES))
    verdict, survived, reasons = said(root, checker)
    assert (verdict, survived, reasons[0]) == ("FAIL", 1, (2, "said_protected")) and (2, "guest_restarted") in reasons


def edit(name, mutate):
    return lambda root: change(root, name, mutate)


def meta(number, mutate):
    return edit(f"{number}-panic/meta.json", lambda rows: mutate(rows[0]))


OTHER = "00000000-0000-4000-8000-000000000000"
CASES = {
    "an orderly restart in the middle": (edit("looks.jsonl", lambda rows: (
        rows[1].update(boot=OTHER), rows[1]["server"].update(boot=OTHER))), "INCOMPLETE", 2, (2, "started_in_between")),
    "a crash of a server that said no": (edit("looks.jsonl", lambda rows: rows[2].update(code=1)), "INCOMPLETE", 2,
                                         (3, "crashed_all_the_same")),
    "a word of another Linux": (edit("looks.jsonl", lambda rows: rows[2]["server"].update(boot=OTHER)), "INCOMPLETE", 2,
                                (3, "crashed_all_the_same")),
    "something that it lacks": (edit("looks.jsonl", lambda rows: rows[2]["server"].update(lacks=["x"])), "INCOMPLETE", 2,
                                (3, "crashed_all_the_same")),
    "nobody asked it": (edit("looks.jsonl", lambda rows: rows.pop(1)), "INCOMPLETE", 1, (2, "not_asked")),
    "nobody asked it at the end": (edit("looks.jsonl", lambda rows: rows.pop()), "INCOMPLETE", 3, (3, "not_asked_at_the_end")),
    "another seed than the one before the first crash": (edit("row.json", lambda rows: rows[0].update(seed=12)), "INCOMPLETE",
                                                         3, (0, "another_plan")),
    "fewer crashes than were planned": (edit("cases.json", lambda rows: rows[0].pop()), "INCOMPLETE", 2, (0, "another_plan")),
    "another commit in between": (meta(2, lambda m: m["provenance"].update(commit="1" * 40)), "INCOMPLETE", 2,
                                  (2, "another_build")),
    "another server": (meta(3, lambda m: m.update(qemu_pid=m["qemu_pid"] + 1)), "INCOMPLETE", 3, (3, "another_server")),
    "a crash without its files": (lambda root: shutil.rmtree(root / "2-panic"), "INCOMPLETE", 1, (2, "no_result")),
    "no old connection": (lambda root: (root / "old-connection.jsonl").unlink(), "INCOMPLETE", 3, (0, "missing_old_connection")),
    "an old connection that ended": (lambda root: connect(root, broke="reset"), "FAIL", 3, (0, "old_connection_ended")),
    "an answer that never came": (lambda root: connect(root, answered=899), "FAIL", 3, (0, "old_connection_ended")),
    "answers of two guests": (lambda root: connect(root, boots=["a", "b"]), "FAIL", 3, (0, "old_connection_ended")),
    "an old connection that felt nothing": (edit("old-connection.jsonl", lambda rows: rows.pop(1)), "INCOMPLETE", 3,
                                            (2, "old_connection_felt_nothing")),
}


@pytest.mark.parametrize("edits,verdict,survived,reason", CASES.values(), ids=CASES)
def test_what_is_no_row(again, checker, edits, verdict, survived, reason):
    edits(again)
    found = said(again, checker)
    assert found[:2] == (verdict, survived) and reason in found[2]


def test_a_row_begins_with_its_first_crash(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    for wrong in (["--from", "2", "--takeover"], [], ["--takeover", "--seed", "1", "2"]):
        monkeypatch.setattr("sys.argv", ["run.py", "--rig", "qemu", "--suite", "A", "--rounds", "2", "--server", "7",
                                         "--run", "none", "--row", *wrong])
        with pytest.raises(SystemExit):
            run.main()
    assert not (tmp_path / "results").exists()
