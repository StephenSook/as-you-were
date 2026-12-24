"""What `worker.py check` says of the output of a round. The output here is made up: it only shows what the check asks for."""
import copy
import hashlib
import json

import pytest

import worker

STEPS = {"end": (1_000, 2_000), "again": (3_000, 4_000), "use": (5_000, 6_000)}  # in milliseconds
NOT_KEPT = "not protected: this server has no part for it"


def look(boot, **machines):
    """One look at the four machines: for each the number of its monitor or none, its boot id, its starts and its text."""
    seen = {}
    for name in worker.NAMES:
        pid, guest, starts, waiting = machines[name]
        seen[name] = {"get": {"on": "worker-0", "phase": "running" if pid else "stopped", "waiting": waiting},
                      "monitors": [{"pid": pid, "began": pid}] if pid else []}
        if pid:
            seen[name]["inside"] = {"code": 0, "out": [guest, "1", "2", str(starts)], "err": ""}
    return {"boot": boot, "machines": seen}


def runs(old, new):
    return [{"InvocationID": old, "ActiveState": "active"}, {"InvocationID": new, "ActiveState": "active"}]


def good():
    first = {name: (at, f"guest-{name}", 1, NOT_KEPT) for at, name in enumerate(worker.NAMES, 11)}
    later = {"stays": first["stays"], "lost": (None, None, None, worker.WHY), "strict": (None, None, None, worker.WHY_ALL),
             "plain": (24, "guest-plain-again", 2, f"{worker.WHY_ALL}; {NOT_KEPT}")}
    end = later | {"lost": (22, "guest-lost-again", 2, NOT_KEPT)}
    answers = [{"ns": at * 1_000_000, "answer": {
        "q": at, "count": at, "boot": "guest-stays", "proof": hashlib.sha256(f"value {at}".encode()).hexdigest()}}
        for at in range(1, 7_000, 10)]
    for count, line in enumerate(answers, 1):
        line["answer"]["count"] = count
    return {
        "meta": {"tree": "none", "value": "value"},
        "before": look("old", **first), "after": look("new", **later), "after-again": look("new", **later),
        "at-the-end": look("new", **end),
        "end": {"boot": "new", "taken_back": 1.0, "worker": 0, "services": {"virtax-worker": runs("a", "b")}},
        "again": {"restarted": {"virtax-control": 0, "virtax-worker": 0},
                  "services": {"virtax-control": runs("c", "d"), "virtax-worker": runs("b", "e")}},
        "use": {"point": {"id": "point", "ready": True}, "lost_is_free": 0.1, "strict_is_free": 0.1, "strict_is_refused": 0.1},
        "answers": answers,
    }


def good_crash():
    """The same after a real crash: two were brought back, one could not be, and one was never kept."""
    said = good()
    refused = "it ran on worker-0 when the Linux of that server ended, and it did not come back: its serial port does not read"
    first = {name: (at, f"guest-{name}", 1, "") for at, name in enumerate(worker.NAMES, 11)} | {
        "plain": (14, "guest-plain", 1, "not protected: the kept memory is full")}
    later = {"stays": (31, "guest-stays", 1, ""), "lost": (None, None, None, refused), "strict": (33, "guest-strict", 1, ""),
             "plain": (34, "guest-plain-again", 2, "it was started again from its disks")}
    end = later | {"lost": (32, "guest-lost-again", 2, "")}
    return {
        "meta": said["meta"] | {"crash": True, "load": "1 1 1"}, "answers": said["answers"], "again": said["again"],
        "before": look("old", **first), "after": look("new", **later), "after-again": look("new", **later),
        "at-the-end": look("new", **end), "protected": dict.fromkeys(worker.NAMES, 0.1),
        "back": {"boot": "new", "stays": 1.0, "strict": 1.0}, "use": {"point": said["use"]["point"], "lost_is_free": 0.1},
    }


def judged(folder, said):
    said = copy.deepcopy(said)
    lines = said.pop("answers")
    steps = STEPS
    if "back" in said:
        steps = {name: STEPS[name] for name in ("again", "use")}
        (folder / "crash.txt").write_text(f"asked_ns={1_500 * 1_000_000}\nboot_before=old\npanic=Kernel panic\n")
    (folder / "caller.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines))
    (folder / "steps.txt").write_text("".join(f"{name} {a * 1_000_000} {b * 1_000_000}\n" for name, (a, b) in steps.items()))
    (folder / "worker.txt").write_text("[1.0] virtax-worker[1]: found a machine running\n")
    (folder / "faults.txt").write_text("")
    for name, what in said.items():
        (folder / f"{name}.json").write_text(json.dumps(what))
    return worker.check(folder)


@pytest.mark.parametrize("said", [good, good_crash])
def test_a_whole_round_is_accepted(tmp_path, said):
    assert judged(tmp_path, said()) == 0


def both_restarts_failed(said):
    said["again"]["restarted"] = {"virtax-control": 1, "virtax-worker": 1}


def restarts_that_were_none(said):
    said["again"]["services"]["virtax-worker"] = runs("b", "b")


def the_worker_did_not_start(said):
    said["end"]["worker"] = 1


def another_worker_has_it(said):
    said["after"]["machines"]["stays"]["get"]["on"] = "worker-1"


def another_linux_answered_in_between(said):
    said["answers"][300]["answer"]["boot"] = "another"


def the_point_failed(said):
    said["use"]["point"] |= {"ready": False, "failed": "no room"}


def its_disk_was_started_from_once_more(said):
    said["at-the-end"]["machines"]["stays"]["inside"]["out"][3] = "2"


def none_answered_while_the_worker_was_away(said):
    # The numbers of the answers show no gap: the caller asks again only once it was answered.
    began, over = (at * 1_000_000 for at in STEPS["end"])
    for line in said["answers"]:
        if line["ns"] > began:
            line["ns"] += over - began


def the_one_that_ended_is_called_running(said):
    said["after"]["machines"]["lost"]["get"]["phase"] = "running"


def its_monitor_is_gone(said):
    said["after"]["machines"]["stays"]["monitors"] = []


def none_answered(said):
    said["answers"] = []


@pytest.mark.parametrize("fault", [
    both_restarts_failed, restarts_that_were_none, the_worker_did_not_start, another_worker_has_it,
    another_linux_answered_in_between, the_point_failed, its_disk_was_started_from_once_more, the_one_that_ended_is_called_running,
    none_answered_while_the_worker_was_away, its_monitor_is_gone, none_answered])
def test_one_fault_is_enough(tmp_path, fault):
    said = good()
    fault(said)
    assert judged(tmp_path, said) in (1, 2)


def the_server_went_on(said):
    for name in ["after", "after-again", "at-the-end"]:
        said[name]["boot"] = "old"


def it_was_not_protected_before(said):
    said["before"]["machines"]["strict"]["get"]["waiting"] = NOT_KEPT


def nothing_says_that_one_was_not_kept(said):
    said["before"]["machines"]["plain"]["get"]["waiting"] = ""


def strict_was_started_from_its_disk(said):
    said["after"]["machines"]["strict"]["inside"]["out"] = ["guest-strict-again", "1", "2", "2"]


def the_damaged_one_was_started(said):
    said["after"]["machines"]["lost"] = copy.deepcopy(said["at-the-end"]["machines"]["lost"])


def the_worker_never_took_it_back(said):
    said["back"]["strict"] = None


def it_did_not_answer_after_the_crash(said):
    said["answers"] = [line for line in said["answers"] if line["ns"] < 3_500 * 1_000_000]


@pytest.mark.parametrize("fault", [
    both_restarts_failed, restarts_that_were_none, another_worker_has_it, another_linux_answered_in_between, the_point_failed,
    its_disk_was_started_from_once_more, its_monitor_is_gone, none_answered, the_server_went_on, it_was_not_protected_before,
    nothing_says_that_one_was_not_kept, strict_was_started_from_its_disk, the_damaged_one_was_started,
    the_one_that_ended_is_called_running, the_worker_never_took_it_back, it_did_not_answer_after_the_crash])
def test_one_fault_after_a_crash_is_enough(tmp_path, fault):
    said = good_crash()
    fault(said)
    assert judged(tmp_path, said) == 1


@pytest.mark.parametrize("name", ["again.json", "steps.txt", "worker.txt", "caller.jsonl", "faults.txt"])
def test_a_round_that_did_not_keep_all_is_not_complete(tmp_path, name):
    judged(tmp_path, good())
    (tmp_path / name).unlink()
    assert worker.check(tmp_path) == 2


def test_a_log_without_a_line_is_not_a_log(tmp_path):
    judged(tmp_path, good())
    (tmp_path / "worker.txt").write_text("-- No entries --\n")
    assert worker.check(tmp_path) == 2
