"""What port.sh and opened.sh call a pass: every connection with every number, whoever speaks first, and nothing unmeasured."""

import copy
import json
import pathlib
import socket
import subprocess
import sys
import types

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import ways

DEAD, BACK = 100.0, 110.0
PRINTED = "ways: before the crash, 90 90 beats\nways: after the crash, 90 90 beats\n"


def told():
    """A round, made up, in which everything went on."""
    sides = {
        side: {"connections": {}, "questions": {}, "asked_here": [], "failed": []} for side in ("caller", "machine")
    }
    for kind, opener, other in (("in", "caller", "machine"), ("out", "machine", "caller")):
        for speaker in ("machine", "caller"):
            for which, opened in (("held", 50.0), ("0.7", DEAD - 0.002), ("1.3", DEAD + 0.1)):
                for side in sides:
                    said, heard = (40, 0) if side == speaker else (0, 40)
                    end = {"said": said, "heard": heard, "wrong": None, "opened": opened, "longest_silence_s": 10.0}
                    sides[side]["connections"][f"{kind}-{which}-{speaker}"] = end
        for asker, answered in (("0.1", 90.0), ("1.1", BACK + 1 if kind == "in" else None)):
            question = {"asked": 89.0, "answered_at": answered, "again_at": BACK + 2, "after_the_crash": True}
            sides[opener]["questions"][f"{kind}-{asker}"] = question
            sides[other]["asked_here"].append(f"{kind}-{asker}")
    well = {"boot": "one", "beats_in_a_second": [90, 90], "disk": True}
    sides["machine"]["machine"] = well
    return {"heard_last": DEAD, "heard_again": BACK, "before": dict(well), **sides}


@pytest.mark.parametrize("kind", ["in", "out"])
def test_a_round_in_which_everything_went_on(kind):
    lines, wrong, lacks = ways.judge(kind, told(), PRINTED)
    assert (wrong, lacks) == ([], []), lines


def broken(kind):
    """Each way in which a round is not good, and whether that is a fault or something that was not measured."""
    opener, other = ("caller", "machine") if kind == "in" else ("machine", "caller")

    def of(side, name):
        return lambda round_: round_[side]["connections"][name]

    for speaker, listener in (("machine", "caller"), ("caller", "machine")):
        for which in ("held", "0.7", "1.3"):
            name = f"{kind}-{which}-{speaker}"
            end, heard = of(opener, name), of(listener, name)
            yield f"{name} is not known", "wrong", lambda r, n=name: r[other]["connections"].pop(n)
            yield f"{name} was reset", "wrong", lambda r, e=end: e(r).update(wrong="Connection reset by peer")
            yield f"{name} lost a number", "wrong", lambda r, e=heard: e(r).update(heard=39)
            yield (
                f"{name} said nothing after the crash",
                "wrong",
                lambda r, n=name: [r[side]["connections"][n].update(said=9, heard=9) for side in ("caller", "machine")],
            )
        old = f"{kind}-0.7-{speaker}"
        yield f"{old} is too old", "lacks", lambda r, n=old: r["caller"]["connections"][n].update(opened=DEAD - 0.02)
    question = f"{kind}-0.1"
    late = {"again_at": None, "after_the_crash": False}
    yield "UDP is silent", "wrong", lambda r: r[opener]["questions"][question].update(late)
    yield "no answer under way", "lacks", lambda r: r[opener]["questions"].pop(f"{kind}-1.1")
    yield "none could be opened", "wrong", lambda r: r[opener]["failed"].append("timed out")
    yield "another start", "wrong", lambda r: r["machine"]["machine"].update(boot="two")
    yield "a processor stands", "wrong", lambda r: r["machine"]["machine"].update(beats_in_a_second=[90, 0])
    yield "a processor is gone", "wrong", lambda r: r["machine"]["machine"].update(beats_in_a_second=[90])
    yield "no disk", "wrong", lambda r: r["machine"]["machine"].update(disk=False)


@pytest.mark.parametrize("kind", ["in", "out"])
def test_each_thing_that_is_missing_or_wrong_stops_the_round(kind):
    for what, sort, spoil in broken(kind):
        round_ = copy.deepcopy(told())
        spoil(round_)
        _, wrong, lacks = ways.judge(kind, round_, PRINTED)
        assert bool(wrong) == (sort == "wrong") and (wrong or lacks), what


@pytest.mark.parametrize("ahead", [0, -90, 5000])
def test_a_question_from_after_the_crash_is_not_one_of_before(ahead):
    round_ = told()
    machine = round_["machine"]
    for end in machine["connections"].values():
        end["opened"] += ahead
    for question in machine["questions"].values():
        question["asked"] += ahead
    late = {"asked": BACK + 1 + ahead, "answered_at": None, "again_at": None, "after_the_crash": False}
    machine["questions"]["out-2.1"] = late
    round_["caller"]["asked_here"].append("out-2.1")
    lines, wrong, lacks = ways.judge("out", round_, PRINTED)
    assert (wrong, lacks) == ([], []) and "UDP: 2 of 2 questions" in lines[2]


def test_the_machine_knows_of_a_short_crash(monkeypatch):
    now = [50.0]
    monkeypatch.setattr(ways.time, "monotonic", lambda: now[0])
    side = types.SimpleNamespace(last_sign=0.0, crashed=False)
    for later, crashed in ((0, False), (0.3, False), (1.6, True), (0.01, True)):
        now[0] += later
        ways.Side.sign(side)
        assert side.crashed is crashed


def test_facts_count_the_rounds_anew(tmp_path):
    good, bad = tmp_path / "good", tmp_path / "bad"
    for folder in good, bad:
        folder.mkdir()
        (folder / "machine.txt").write_text(PRINTED)
    (good / "told.json").write_text(json.dumps(dict(told(), silence_s=2.0)))
    round_ = dict(told(), silence_s=3.0)
    round_["caller"]["connections"]["in-0.7-machine"]["heard"] = 1
    (bad / "told.json").write_text(json.dumps(round_))
    found = {one["id"]: (one["value"], one["n"], one["worst"]) for one in ways.facts("x", "c", [good, bad])}
    assert found["network-x-rounds"] == (1, 2, None)
    assert found["network-x-in"] == (7, 8, None) and found["network-x-in-late"] == (3, 4, None)
    assert found["network-x-out"] == (8, 8, None) and found["network-x-out-udp"] == (4, 4, None)
    assert found["network-x-silence"] == (2.5, 2, 3.0) and found["network-x-silence-shortest"] == (2.0, 2, None)


def test_what_was_said_and_not_heard_is_waited_for():
    round_ = told()
    assert ways.on_their_way(round_) == []
    round_["machine"]["connections"]["out-0.7-caller"]["heard"] = 30
    round_["caller"]["connections"]["in-held-machine"]["heard"] = 30
    assert sorted(ways.on_their_way(round_)) == ["in-held-machine", "out-0.7-caller"]
    round_["caller"]["connections"]["in-held-machine"]["wrong"] = "Connection reset by peer"
    assert ways.on_their_way(round_) == ["out-0.7-caller"]


def test_nothing_is_said_on_a_connection_before_its_name():
    ours, theirs = socket.socketpair()
    theirs.setblocking(False)
    end = types.SimpleNamespace(connection=ours, opened=None, said=0, wrong=None)
    side = types.SimpleNamespace(ends={"in-1-caller": end}, quiet=False, me="caller")
    ways.Side.say(side, 0)
    with pytest.raises(BlockingIOError):
        theirs.recv(9)
    end.opened = 1.0
    ways.Side.say(side, 0)
    assert theirs.recv(9) == b"1\n"


DYING = """
import sys, threading, types
sys.path.insert(0, sys.argv[1])
import ways
ways.Machine = lambda far: types.SimpleNamespace(start=threading.Thread(target=int, args=("no number",)).start)
ways.main(["machine", "nowhere"])
"""


def test_a_side_ends_when_one_of_its_threads_dies():
    here = pathlib.Path(ways.__file__).parent
    ended = subprocess.run([sys.executable, "-c", DYING, here], capture_output=True, timeout=15, check=False)
    assert ended.returncode == 1 and b"no number" in ended.stderr


def test_a_console_without_a_word_is_not_measured():
    assert len(ways.judge("in", told(), "")[2]) == 2


def test_an_empty_round_is_no_pass():
    empty = told()
    for side in ("caller", "machine"):
        empty[side].update(connections={}, questions={}, asked_here=[])
    for kind in ("in", "out"):
        assert ways.judge(kind, empty, PRINTED)[2]
