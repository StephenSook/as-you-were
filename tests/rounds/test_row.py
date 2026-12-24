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

OTHER = "00000000-0000-4000-8000-000000000000"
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
        assert (crash["cpus"], crash["memory_kb"], crash["grow_ms"]) == (2, 2000000, 700)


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


# From the ranges that are set aside for examples, in each form in which a server could say one.
SECRET = ["192.0.2.7", "192.0.2.7:8080", "192.0.2.0/24", "2001:db8::7", "[2001:db8::7]:22", "fe80::1%eth0", "::7", "2001:DB8:0:0:0:0:0:7",
          "::ffff:192.0.2.7", "02:00:5e:10:00:01", "02-00-5e-10-00-01", "0200.5e10.0001", "0000:41:00.0", "41:00.0", "a.example",
          "http://a.example/x", "root@a.example", "/sys/bus/pci/devices/0000:41:00.0", "/home/somebody/x", "0xffffffff81000000",
          "(192.0.2.7)", "at=192.0.2.7", "'02:00:5e:10:00:01'", "192.0.2.7."]


@pytest.mark.parametrize("secret", SECRET)
def test_no_address_of_a_server_is_kept_or_shown(secret, tmp_path, monkeypatch, capsys):
    """Not in the file and not on the screen, wherever `raise` puts it."""
    monkeypatch.setattr(ready, "READY", 0)
    why = f"the card {secret} does not answer"

    class Server:
        call = None

        def again(self, *_, **__):
            server = dict(boot=OTHER, at_ms=9000, lacks=[why], by=secret)
            grown = dict(cpus=2, memory_kb=7, micros=9, reasons=[why], place=[secret, 1], left=[dict(why=why, by=secret)],
                         steps=[dict(what=secret, micros=1)])
            return "\n".join([OTHER, "8.00 1.00", "2", "7", "1", json.dumps(server), json.dumps(grown),
                              f"NOT PROTECTED: {why}", secret, ""])
    assert ready.looks_of(Server(), tmp_path)(1) is False
    kept, shown = (tmp_path / "looks.jsonl").read_text(), capsys.readouterr().out
    core = secret.strip("()'.").removeprefix("at=")
    for text in kept, shown:
        assert core not in text and "NOT PROTECTED: the card <cut> does not answer" in text
    look, = record.rows(tmp_path / "looks.jsonl")
    assert look["server"] == dict(boot=OTHER, at_ms=9000, lacks=["the card <cut> does not answer"])
    assert look["grown"] == dict(cpus=2, memory_kb=7, micros=9, reasons=["the card <cut> does not answer"])
    assert ready.kept(look) == look


def test_an_answer_that_cannot_be_read_is_not_shown(tmp_path):
    class Server:
        call = None

        def again(self, *_, **__):
            return f"{OTHER}\n8.00 1.00\n192.0.2.7\n7\n0\n\n\n"
    with pytest.raises(ValueError) as error:
        ready.looks_of(Server(), tmp_path)(1)
    assert "192" not in str(error.value) and error.value.__suppress_context__


@pytest.mark.parametrize("before", ["", "NOT PROTECTED: "])
def test_a_line_of_the_kernel_is_not_quoted(before):
    """`raise` quotes one, about an error of the hardware. A name of letters alone in it would pass as a word."""
    why = "the hardware of the dead Linux had reported an error"
    said = f"{before}{why} (alpha kernel: EDAC sbridge: error on alpha), and which memory is broken is not known here"
    assert ready.plain(said) == before + why == ready.plain(before + why)


def test_the_words_of_raise_stay_readable():
    for line in ("NOT PROTECTED: no second Linux is loaded yet. One is being made ready (/run/raise/growing)",
                 "NOT PROTECTED: the monitor, process 4711, does not know VIRTAX_KEEP_MACHINES",
                 "the stop of 8 processors is watched, and running are 16"):
        assert ready.plain(line) == line


def edit(name, mutate):
    return lambda root: change(root, name, mutate)


def meta(number, mutate):
    return edit(f"{number}-panic/meta.json", lambda rows: mutate(rows[0]))


CASES = {
    "an orderly restart in the middle": (edit("looks.jsonl", lambda rows: (
        rows[1].update(boot=OTHER), rows[1]["server"].update(boot=OTHER))), "INCOMPLETE", 2, (2, "started_in_between")),
    "a crash of a server that said no": (edit("looks.jsonl", lambda rows: rows[2].update(code=1)), "INCOMPLETE", 2,
                                         (3, "crashed_all_the_same")),
    "a word of another Linux": (edit("looks.jsonl", lambda rows: rows[2]["server"].update(boot=OTHER)), "INCOMPLETE", 2,
                                (3, "crashed_all_the_same")),
    "an older word of the same Linux": (edit("looks.jsonl", lambda rows: rows[2]["server"].update(at_ms=rows[2]["up_ms"] - 1)),
                                        "INCOMPLETE", 2, (3, "crashed_all_the_same")),
    "something that it lacks": (edit("looks.jsonl", lambda rows: rows[2]["server"].update(lacks=["x"])), "INCOMPLETE", 2,
                                (3, "crashed_all_the_same")),
    "words that nobody cut": (edit("looks.jsonl", lambda rows: rows[0]["said"].append("192.0.2.7")), "INCOMPLETE", 3,
                              (0, "uncut_words")),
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
    "an old connection that was cut off": (edit("old-connection.jsonl", lambda rows: rows.pop()), "INCOMPLETE", 3,
                                           (0, "missing_old_connection")),
    "an empty file of the old connection": (edit("old-connection.jsonl", lambda rows: rows.clear()), "INCOMPLETE", 3,
                                            (0, "missing_old_connection")),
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


@pytest.mark.parametrize("name", ["row.json", "cases.json", "looks.jsonl"])
def test_a_folder_that_does_not_read_is_no_failure(again, checker, monkeypatch, capsys, name):
    """1 is the code of FAIL, and Python ends with 1 after an error too."""
    monkeypatch.setattr(record, "build", lambda _: checker)
    monkeypatch.setattr("sys.argv", ["row.py", str(again)])
    assert row.main() == 0
    (again / name).write_text("{}\n")
    assert row.main() == 2
    (again / name).unlink()
    assert row.main() == 2
    assert capsys.readouterr().out.count("INCOMPLETE: ") == 2


def test_a_row_begins_with_its_first_crash(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    for wrong in (["--from", "2", "--takeover"], [], ["--takeover", "--seed", "1", "2"]):
        monkeypatch.setattr("sys.argv", ["run.py", "--rig", "qemu", "--suite", "A", "--rounds", "2", "--server", "7",
                                         "--run", "none", "--row", *wrong])
        with pytest.raises(SystemExit):
            run.main()
    assert not (tmp_path / "results").exists()
