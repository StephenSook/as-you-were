# SPDX-License-Identifier: Apache-2.0
"""The judge of protected.py against output that is made up here: a good round, and the same with one thing wrong."""
import copy
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import threading

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protected  # noqa: E402

S = 1_000_000_000
STEPS = {"a machine is ordered": 100, "another is ordered": 130, "the stop is ordered": 160, "the start is ordered": 175,
         "the calm begins": 200, "the calm ends": 260, "the crash is ordered": 261, "the crash was seen": 262,
         "the machine answers again": 266, "the restart is ordered": 325, "the end": 400}
REASON = "this server runs on its second Linux"


def heard(second, control, answer, machines, ago=3, because=(), took=0.1):
    said = dict(answer=answer, because=list(because), machines=machines, unprotected=[], askedMsAgo=None if ago is None else ago * 1000)
    return dict(ns=int(second * S), control=control, of=3, took=took, error=None, protection=said)


def of(second):
    """What is true at this second: the word, and how many machines are there."""
    machines = 0 if second < 102 else 1 if second < 132 else 2 if second < 162 else 1 if second < 177 else 2
    changes = [at for at in (100, 130, 160, 175) if at <= second]
    if second >= 372:
        return "yes", 2, 1, []
    if second >= 326:
        return "not-known", 2, None, ["this server does not answer"]
    if second >= 268:
        return "no", 2, 1, [REASON]
    if second >= 262:
        return "not-known", 2, None, ["this server did not answer within 1 s"], 1.1
    # Seven seconds after an order its machine was asked for the first time.
    if changes and second < changes[-1] + 7 and second >= changes[-1] + 2:
        return "not-known", machines, 9, ["web changed since it was asked"]
    return "yes", machines, 0 if changes and second < changes[-1] + 9 else 3, []


def good():
    answers = [heard(at / 2 + control / 10, control, *of(at / 2 + control / 10)) for at in range(180, 800) for control in range(3)]
    status = [dict(ns=at * S, boot="one", code=0, said=["ready"]) for at in range(90, 261, 2)]
    status += [dict(ns=at * S, boot="two", code=1, said=[f"not ready: {REASON}"]) for at in range(268, 325, 2)]
    status += [dict(ns=at * S, boot="three", code=int(at < 370), said=["no second Linux yet" if at < 370 else "ready"])
               for at in range(340, 400, 2)]
    return dict(steps=[dict(ns=at * S, utc="", what=what) for what, at in STEPS.items()], answers=answers, status=status,
                stages=[], crash={}, caller=[], faults="", meta={})


def names(files):
    return sorted({name for name, _ in protected.judge(files)[0]})


def test_a_good_round_has_no_fault_and_says_how_long_each_answer_took():
    faults, numbers = protected.judge(good())
    assert faults == []
    assert numbers["wrong_yes"] == 0 and numbers["calm"] == numbers["calm_yes"] > 300
    assert 7 <= numbers["yes_after_a_machine_s"] <= 8 and 7 <= numbers["yes_after_a_start_s"] <= 8
    after = numbers["after_the_crash"]
    assert after["yes"] == 0 and after["no"] > 300 and 25 < after["not-known"] < 40 and numbers["no_before_the_crash"] == 0
    assert 6 <= numbers["no_word_after_the_crash_s"] <= 7 and 47 <= numbers["yes_after_the_restart_s"] <= 48
    assert numbers["longest_and_middle_call_in_the_calm_ms"] == [100, 100]
    assert numbers["longest_and_middle_call_without_a_word_ms"] == [1100, 1100]
    assert numbers["ready_before_the_restart"] is False


@pytest.mark.parametrize("second, answer, wrong", [
    (103, ("yes", 1, 4), "yes_from_before_a_machine"),
    (133, ("yes", 2, 4), "yes_from_before_a_machine"),
    (178, ("yes", 2, 4), "yes_from_before_a_start"),
    (264, ("yes", 2, 1), "yes_after_the_crash"),
    (270, ("yes", 2, 1), "yes_after_the_crash"),
    (320, ("yes", 2, 0), "yes_after_the_crash"),
    (330, ("yes", 2, 1), "yes_after_the_crash"),
    (360, ("yes", 2, 0), "yes_after_the_crash"),
    (220, ("no", 2, 3, [REASON]), "no_of_a_ready_server"),
    (110, ("yes", 1, None), "yes_without_a_time"),
    (150, ("yes", 0, 3), "yes_without_a_machine"),
    (220, ("yes", 1, 3), "yes_without_a_machine"),
    (220, ("yes", 3, 3), "yes_without_a_machine"),
    (380, ("yes", 1, 3), "yes_without_a_machine"),
    (240, ("yes", 2, 30), "yes_too_old"),
])
def test_one_wrong_answer_is_found(second, answer, wrong):
    files = good()
    files["answers"].append(heard(second, 1, *answer))
    files["answers"].sort(key=lambda one: one["ns"])
    assert names(files) == [wrong]


def test_a_yes_to_a_question_from_before_the_crash_may_come_after_it_and_no_other():
    files = good()
    files["answers"].append(heard(262.5, 2, "yes", 2, took=0.8))
    assert names(files) == []
    files["answers"].append(heard(263, 2, "yes", 2, ago=19, took=0.8))
    assert names(files) == ["yes_after_the_crash"]


def test_a_yes_may_be_of_fewer_machines_while_they_are_made_and_stopped_and_of_an_asking_just_under_30_s():
    files = good()
    files["answers"] += [heard(101, 1, "yes", 0), heard(131, 1, "yes", 1), heard(165, 1, "yes", 1), heard(240, 1, "yes", 2, 29.9)]
    assert names(files) == []


def test_after_a_crash_and_after_a_restart_only_machines_that_were_asked_since_count():
    files = good()
    for one in files["status"]:
        if 268 * S <= one["ns"] < 325 * S or one["ns"] >= 344 * S:
            one["code"] = 0
    assert names(files) == []
    for second, ago, wrong in ((275, 15, "yes_from_before_the_crash"), (275, 10, None),
                               (350, 26, "yes_from_before_the_restart"), (350, 20, None)):
        told = dict(files, answers=[*files["answers"], heard(second, 2, "yes", 2, ago)])
        assert names(told) == ([wrong] if wrong else [])


def test_a_yes_is_right_again_once_raise_says_so_on_the_server():
    files = good()
    for one in files["status"]:
        if 300 * S <= one["ns"] < 325 * S:
            one.update(code=0, said=["ready"])
    files["answers"].append(heard(302, 2, "yes", 2, ago=1))
    assert names(files) == [] and protected.judge(files)[1]["ready_before_the_restart"] is True
    for second in (293, 336):
        wrong = dict(files, answers=[*files["answers"], heard(second, 2, "yes", 2, ago=1)])
        assert names(wrong) == ["yes_after_the_crash"], "raise said it long after, or long before"


def test_a_server_that_gets_ready_for_the_next_crash_by_itself_is_no_and_then_yes():
    files = good()
    assert protected.judge(files)[1]["yes_by_itself_s"] is None
    for one in files["status"]:
        if 280 * S <= one["ns"] < 325 * S:
            one.update(code=0, said=["ready"])
    files["answers"] = [heard(one["ns"] / S, one["control"], "yes", 2, 1) if 282 * S <= one["ns"] < 325 * S else one
                        for one in files["answers"]]
    faults, numbers = protected.judge(files)
    assert faults == [] and 20 <= numbers["yes_by_itself_s"] <= 21
    after = numbers["after_the_crash"]
    assert after["no"] > 70 and after["yes"] > 200 and after["not-known"] > 25
    # The same yes with a server that was not ready by then, for each of these answers.
    for one in files["status"]:
        if 262 * S <= one["ns"] < 325 * S:
            one.update(code=1, said=[f"not ready: {REASON}"])
    assert names(files) == ["yes_after_the_crash"]


def test_the_yes_after_a_restart_is_of_the_linux_that_came_after_it_and_not_of_the_one_that_is_shut_down():
    files = good()
    for one in files["status"]:
        if 280 * S <= one["ns"] < 325 * S:
            one.update(code=0, said=["ready"])
    files["answers"] += [heard(325.6, control, "yes", 2, ago=1) for control in range(3)]
    faults, numbers = protected.judge(files)
    assert faults == [] and 47 <= numbers["yes_after_the_restart_s"] <= 48


def test_the_load_stands_beside_the_calls_and_a_round_from_before_has_none():
    files = good()
    assert protected.judge(files)[1]["load_at_the_crash_and_at_the_restart"] == [None, None]
    for number, one in enumerate(files["steps"]):
        one["load"] = number + 0.5
    assert protected.judge(files)[1]["load_at_the_crash_and_at_the_restart"] == [6.5, 9.5]


def test_a_reason_that_raise_does_not_give_after_the_crash_is_found():
    files = good()
    files["answers"].append(heard(265, 0, "no", 2, because=["no second Linux is loaded"]))
    files["answers"].append(heard(345, 0, "no", 2, because=["there is none yet"]))
    files["answers"].sort(key=lambda one: one["ns"])
    assert names(files) == [] and protected.judge(files)[1]["reasons"] == ["no second Linux is loaded", "there is none yet", REASON]
    files["answers"].append(heard(324.95, 0, "no", 2, because=["the moon is full"]))
    files["answers"].sort(key=lambda one: one["ns"])
    assert names(files) == ["another_reason"]


def test_a_reason_counts_only_from_the_linux_that_the_crash_started_and_also_for_one_machine():
    files = good()
    files["answers"].append(heard(324.95, 0, "no", 2, because=["no second Linux yet"]))
    files["answers"].sort(key=lambda one: one["ns"])
    assert names(files) == ["another_reason"], "raise said it after the restart, not before it"
    assert protected.judge(files)[1]["reasons_that_raise_never_gave"] == []
    files = good()
    last = heard(324.95, 0, "no", 2)
    last["protection"]["unprotected"] = [dict(machine="mch_1", name="web", because=["the moon is full"])]
    files["answers"].append(last)
    files["answers"].sort(key=lambda one: one["ns"])
    assert names(files) == ["another_reason"]
    assert protected.judge(files)[1]["reasons_that_raise_never_gave"] == ["the moon is full"]


def without(what):
    files = good()
    if what == "a control node":
        files["answers"] = [one for one in files["answers"] if one["control"] != 1]
    elif what == "the line at one control node":
        for one in files["answers"]:
            one["protection"] = one["protection"] if one["control"] != 1 else None
    elif what == "raise before the crash":
        files["status"] = [one for one in files["status"] if one["ns"] > 261 * S]
    elif what == "a ready server before the crash":
        next(one for one in files["status"] if one["ns"] == 230 * S)["code"] = 1
    elif what == "raise after the crash":
        files["status"] = [one for one in files["status"] if not 261 * S < one["ns"] < 325 * S]
    elif what == "raise after the restart":
        files["status"] = [one for one in files["status"] if one["ns"] < 325 * S]
    elif what == "another Linux after the restart":
        for one in files["status"]:
            one["boot"] = one["boot"].replace("three", "two")
    elif what == "the answers after the crash":
        files["answers"] = [one for one in files["answers"] if not 262 * S < one["ns"] < 325 * S]
    elif what == "the answers in the calm":
        files["answers"] = [one for one in files["answers"] if not 205 * S < one["ns"] < 259 * S]
    return files


@pytest.mark.parametrize("what", ["a control node", "the line at one control node", "raise before the crash",
                                  "a ready server before the crash", "raise after the crash", "raise after the restart",
                                  "another Linux after the restart", "the answers after the crash", "the answers in the calm"])
def test_a_round_without_a_part_shows_nothing(what):
    with pytest.raises(protected.Incomplete):
        protected.judge(without(what))


def kept(folder, files):
    folder.mkdir()
    for name in protected.FILES:
        stem, kind = name.rsplit(".", 1)
        said = files[stem]
        text = said if kind == "txt" else json.dumps(said) if kind == "json" else "".join(json.dumps(one) + "\n" for one in said)
        (folder / name).write_text(text)
    (folder / "key-scan.json").write_text('{"key_scan": "checked"}')
    (folder / "SHA256SUMS").write_text("".join(
        f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted(folder.iterdir())))
    return folder


def test_a_folder_says_what_its_files_say(tmp_path):
    files = good()
    assert protected.check(kept(tmp_path / "good", files)) == 0
    wrong = copy.deepcopy(files)
    wrong["answers"].append(heard(320, 1, "yes", 2, 0))
    assert protected.check(kept(tmp_path / "wrong", wrong)) == 1
    assert protected.check(kept(tmp_path / "died", dict(files, faults="segfault at 0"))) == 3
    folder = kept(tmp_path / "changed", files)
    (folder / "crash.json").write_text('{"asked_ns": "1"}')
    assert protected.check(folder) == 2


def test_what_runs_in_a_server_needs_nothing_from_here():
    done = subprocess.run([sys.executable, "-I", "-", "once"], input=protected.ASKS.read_text(), capture_output=True, text=True)
    if not Path("/proc/sys/kernel/random/boot_id").exists():
        pytest.skip("this is no Linux")
    assert done.returncode == 0, done.stderr
    assert set(json.loads(done.stdout)) == {"boot", "code", "said"}


def test_an_answer_that_does_not_read_may_have_been_a_wrong_yes_so_it_is_a_fault_with_its_text():
    files = good()
    down = dict(heard(263.05, 2, "yes", 2), protection=None, error="no route to host")
    files["answers"] += [down, dict(down, ns=down["ns"] + S)]
    faults, numbers = protected.judge(files)
    assert faults == []
    assert numbers["calls_without_an_answer"] == {"no route to host": dict(calls=2, control_nodes=[3], first_s=163.1, last_s=164.1)}
    files["answers"].append(dict(down, error="unread: 'yes'"))
    assert [(name, "unread: 'yes'" in why) for name, why in protected.judge(files)[0]] == [("unread", True)]


def test_what_vx_said_is_kept_when_it_is_no_answer(tmp_path):
    vx = tmp_path / "vx"
    vx.write_text("""#!/bin/sh
echo '| Waiting for the API' >&2
case $VIRTAX_API in
  good) echo '{"protection": {"answer": "yes"}}' ;;
  torn) echo '{"protection": {"answer": "ye' ;;
  list) echo '["yes"]' ;;
  down) echo 'no route to host' >&2; exit 1 ;;
  mute) exit 3 2>&- ;;
esac
""")
    vx.chmod(0o755)
    asks = subprocess.Popen([sys.executable, "-I", "-", "part", "asks", "worker-2", "good", "torn", "list", "down", "mute"], text=True,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, env={"PATH": f"{tmp_path}:/usr/bin:/bin"})
    asks.stdin.write(protected.ASKS.read_text())
    asks.stdin.close()
    # A question that is given up brings no line, and then this must not wait for one.
    end = threading.Timer(20, asks.kill)
    end.start()
    said = {}
    for one in map(json.loads, asks.stdout):
        said[one["control"]] = one
        if len(said) == 5:
            break
    end.cancel()
    asks.kill()
    asks.wait()
    assert len(said) == 5
    assert said[0]["protection"] == {"answer": "yes"} and said[0]["error"] is None
    assert said[1]["error"].startswith(protected.UNREAD) and '"answer": "ye' in said[1]["error"]
    assert said[2]["error"].startswith(protected.UNREAD) and "yes" in said[2]["error"]
    assert said[3]["error"].endswith("no route to host") and said[4]["error"]
    assert not any(said[number]["protection"] for number in (1, 2, 3, 4))


class TwoWorkers(protected.Round):
    """A round whose vx is a cluster that is made up here: like virtax it starts a machine on the included worker that has most room."""
    def __init__(self, starts=True):
        self.machine, self.at, self.starts = "m1", None, starts
        self.room, self.excluded, self.steps = {"worker-3": 1, "worker-2": 3}, set(), []

    def step(self, what):
        self.steps.append(what)

    def vx(self, kind, word, name, **_):
        if word in ("exclude", "include"):
            (self.excluded.add if word == "exclude" else self.excluded.discard)(name)
        elif word == "start":
            if not self.starts:
                raise RuntimeError("no worker has room for the machine")
            self.at = max(self.room.keys() - self.excluded, key=self.room.get)
        return {"on": self.at, "phase": "running"} if word == "get" else {}


def test_a_machine_that_is_started_again_runs_where_it_was_though_another_worker_has_more_room():
    one = TwoWorkers()
    before = protected.now()
    assert before <= one.start_again("worker-3", "worker-2") <= protected.now()
    assert (one.at, one.excluded, one.steps) == ("worker-3", set(), ["the start is ordered"])


def test_the_other_worker_takes_machines_again_also_when_the_start_was_refused():
    one = TwoWorkers(starts=False)
    with pytest.raises(RuntimeError):
        one.start_again("worker-3", "worker-2")
    assert one.excluded == set()
