"""What `worker.py check` says of the output of a round. The output here is made up: it only shows what the check asks for."""
import copy
import hashlib
import json

import pytest

import worker

STEPS = {"end": (1_000, 2_000), "again": (3_000, 4_000), "use": (5_000, 6_000)}  # in milliseconds
NOT_KEPT = "not protected: this server has no part for it"
SECOND = f"{worker.AFTER_A_CRASH} It is not protected: this Linux is the second one"
STUCK = {"lacks": ["this Linux is the second one"], "restart": True}
READY = {"lacks": [], "restart": False}


def look(boot, worker_run="a", **machines):
    """One look at the four machines: for each the number of its monitor or none, its boot id, its starts and its text."""
    seen = {}
    for name in worker.NAMES:
        pid, guest, starts, waiting = machines[name]
        seen[name] = {"get": {"on": "worker-0", "phase": "running" if pid else "stopped", "waiting": waiting,
                              "shape": {"memory": 448 << 20}},
                      "monitors": [{"pid": pid, "began": pid}] if pid else []}
        if pid:
            seen[name]["inside"] = {"code": 0, "out": [guest, "1", "2", str(starts)], "err": ""}
    return {"boot": boot, "machines": seen, "files": [], "room": {"pages": 1982 << 20, "free": 1 << 30},
            "worker": {"InvocationID": worker_run, "ActiveState": "active"}, "second": [STUCK, STUCK]}


def runs(old, new):
    return [{"InvocationID": old, "ActiveState": "active"}, {"InvocationID": new, "ActiveState": "active"}]


def answers_of(name):
    answers = [{"ns": at * 1_000_000, "answer": {
        "q": at, "count": at, "boot": f"guest-{name}", "proof": hashlib.sha256(f"value {at}".encode()).hexdigest()}}
        for at in range(1, 7_000, 10)]
    for count, line in enumerate(answers, 1):
        line["answer"]["count"] = count
    return answers + [{"ns": 7_001 * 1_000_000, "end": "time is over"}]


def good():
    first = {name: (at, f"guest-{name}", 1, NOT_KEPT) for at, name in enumerate(worker.NAMES, 11)}
    later = {"stays": first["stays"], "lost": (None, None, None, worker.WHY), "strict": (None, None, None, worker.WHY_ALL),
             "plain": (24, "guest-plain-again", 2, f"{worker.WHY_ALL}; {NOT_KEPT}")}
    end = later | {"lost": (22, "guest-lost-again", 2, NOT_KEPT)}
    return {
        "meta": {"tree": "none", "value": "value"},
        "before": look("old", **first), "after": look("new", **later), "after-again": look("new", **later),
        "at-the-end": look("new", **end),
        "end": {"boot": "new", "taken_back": 1.0, "worker": 0, "services": {"virtax-worker": runs("a", "b")}},
        "again": {"restarted": {"virtax-control": 0, "virtax-worker": 0},
                  "services": {"virtax-control": runs("c", "d"), "virtax-worker": runs("b", "e")}},
        "use": {"point": {"id": "point", "ready": True}, "lost_is_free": 0.1, "strict_is_free": 0.1, "strict_is_refused": 0.1},
        "answers": answers_of("stays"),
    }


def good_crash():
    """The same after a real crash: two were brought back, one could not be, and one was never kept."""
    said = good()
    refused = "it ran when this server's Linux ended and did not come back: its serial port does not read"
    first = {name: (at, f"guest-{name}", 1, "") for at, name in enumerate(worker.NAMES, 11)} | {
        "plain": (14, "guest-plain", 1, "not protected: the kept memory is full")}
    later = {"stays": (31, "guest-stays", 1, SECOND), "lost": (None, None, None, refused), "strict": (33, "guest-strict", 1, SECOND),
             "plain": (34, "guest-plain-again", 2, "it was started again from its disks")}
    end = later | {"lost": (32, "guest-lost-again", 2, "")}
    return {
        "meta": said["meta"] | {"crash": True, "load": "1 1 1"}, "answers": said["answers"], "again": said["again"],
        "before": look("old", **first), "after": look("new", **later), "after-again": look("new", **later),
        "at-the-end": look("new", **end), "protected": dict.fromkeys(worker.NAMES, 0.1),
        "back": {"boot": "new", "stays": 1.0, "strict": 1.0}, "use": {"point": said["use"]["point"], "lost_is_free": 0.1},
    }


def good_after_restarts():
    """A crash of the server whose worker had been started again three times."""
    said = good_crash()
    said["meta"]["after_restarts"] = "restarts-1"
    return said | {"restarted": copy.deepcopy(said["before"])}


def good_restarts():
    """No crash: the worker of four healthy machines was started again three times."""
    first = {name: (at, f"guest-{name}", 1, "") for at, name in enumerate(worker.NAMES, 11)} | {
        "plain": (14, "guest-plain", 1, "not protected: the kept memory is full")}
    said = {"meta": {"tree": "none", "value": "value", "load": "1 1 1", "restarts": 3},
            "protected": dict.fromkeys(worker.NAMES, 0.1), "before": look("old", "a", **first),
            "answers": {name: answers_of(name) for name in worker.NAMES}}
    for at, (old, new) in enumerate(["ab", "bc", "cd"], 1):
        said[f"restart-{at}"] = {"restarted": {"virtax-worker": 0}, "services": {"virtax-worker": runs(old, new)}}
        said[f"after-{at}"] = look("old", new, **first)
    return said


def judged(folder, said):
    said = copy.deepcopy(said)
    lines = said.pop("answers")
    steps = STEPS
    if isinstance(lines, dict):
        steps = {f"restart-{at}": times for at, times in enumerate(STEPS.values(), 1)}
        for name, those in lines.items():
            (folder / f"caller-{name}.jsonl").write_text("".join(json.dumps(line) + "\n" for line in those))
        lines = []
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


@pytest.mark.parametrize("said", [good, good_crash, good_after_restarts, good_restarts])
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


def its_monitor_is_gone(said):
    said["after"]["machines"]["stays"]["monitors"] = []


def none_answered(said):
    said["answers"] = []


@pytest.mark.parametrize("fault", [
    both_restarts_failed, restarts_that_were_none, the_worker_did_not_start, another_worker_has_it,
    another_linux_answered_in_between, the_point_failed, its_disk_was_started_from_once_more,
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


def one_that_was_called_protected_was_started_from_its_disk(said):
    said["before"]["machines"]["plain"]["get"]["waiting"] = "something else"


def nothing_says_that_another_crash_would_end_it(said):
    said["after"]["machines"]["stays"]["get"]["waiting"] = ""


def it_waits_for_something(said):
    said["at-the-end"]["machines"]["strict"]["get"]["waiting"] = "not known yet: which machine it has"


def the_kept_region_was_full(said):
    said["before"]["room"]["free"] = 0


def the_caller_ended_by_itself(said):
    said["answers"][-1]["end"] = "ConnectionResetError: reset"


def the_caller_never_ended(said):
    del said["answers"][-1]


@pytest.mark.parametrize("fault", [
    one_that_was_called_protected_was_started_from_its_disk, nothing_says_that_another_crash_would_end_it, it_waits_for_something,
    the_kept_region_was_full, the_caller_ended_by_itself, the_caller_never_ended,
    both_restarts_failed, restarts_that_were_none, another_worker_has_it, another_linux_answered_in_between, the_point_failed,
    its_disk_was_started_from_once_more, its_monitor_is_gone, none_answered, the_server_went_on, it_was_not_protected_before,
    nothing_says_that_one_was_not_kept, strict_was_started_from_its_disk, the_damaged_one_was_started,
    the_worker_never_took_it_back, it_did_not_answer_after_the_crash])
def test_one_fault_after_a_crash_is_enough(tmp_path, fault):
    said = good_crash()
    fault(said)
    assert judged(tmp_path, said) == 1


def ready_again(waiting="", second=(READY, READY)):
    """A crash after which the server got ready for the next one, as `raise grow` makes it."""
    said = good_crash()
    for at in ["after", "after-again", "at-the-end"]:
        said[at]["second"] = list(second)
        for name in ["stays", "strict"]:
            said[at]["machines"][name]["get"]["waiting"] = waiting
    return said


NOBODY_LOOKED = "not protected: whether this server is ready for a crash is not known: nobody has looked"


@pytest.mark.parametrize("waiting,second", [
    ("", (READY, READY)), (NOBODY_LOOKED, (None, None)), (NOBODY_LOOKED, (None, READY)), ("", (None, READY)),
    ("not protected: the image is another one", ({"lacks": ["the image is another one"], "restart": False},) * 2)])
def test_a_server_that_is_ready_again_needs_no_restart(tmp_path, waiting, second):
    assert judged(tmp_path, ready_again(waiting, second)) == 0


@pytest.mark.parametrize("waiting,second", [
    (SECOND, (READY, READY)), (NOBODY_LOOKED, (READY, READY)), ("", (None, None)), ("", (STUCK, STUCK)),
    (NOBODY_LOOKED, (STUCK, STUCK)), (SECOND, ({"lacks": ["the image is another one"], "restart": False},) * 2)])
def test_a_machine_that_says_something_else_than_its_server_is_a_fault(tmp_path, waiting, second):
    assert judged(tmp_path, ready_again(waiting, second)) == 1


def other_machines_than_those_of_the_restarts(said):
    said["restarted"]["machines"]["stays"]["monitors"] = [{"pid": 99, "began": 99}]


def the_worker_was_started_again_in_between(said):
    said["restarted"]["worker"]["InvocationID"] = "another"


@pytest.mark.parametrize("fault", [other_machines_than_those_of_the_restarts, the_worker_was_started_again_in_between])
def test_a_crash_after_restarts_comes_to_the_same_machines(tmp_path, fault):
    said = good_after_restarts()
    fault(said)
    assert judged(tmp_path, said) == 1


def a_restart_failed(said):
    said["restart-2"]["restarted"]["virtax-worker"] = 1


def one_restart_was_none(said):
    said["restart-3"]["services"]["virtax-worker"] = runs("c", "c")


def the_worker_ended_once_more_by_itself(said):
    said["after-2"]["worker"]["InvocationID"] = "x"


def the_worker_ended_between_two_restarts(said):
    said["restart-3"]["services"]["virtax-worker"][0]["InvocationID"] = "x"


def there_were_only_two(said):
    said["meta"]["restarts"] = 2
    del said["restart-3"], said["after-3"]


def one_was_ended_and_started_from_its_disk(said):
    said["after-2"]["machines"]["plain"] |= {
        "monitors": [{"pid": 44, "began": 44}], "inside": {"code": 0, "out": ["guest-plain-again", "1", "2", "2"], "err": ""}}


def the_same_number_is_another_monitor(said):
    said["after-3"]["machines"]["lost"]["monitors"][0]["began"] = 99


def one_has_two_monitors(said):
    said["after-1"]["machines"]["lost"]["monitors"].append({"pid": 45, "began": 45})


def one_is_refused(said):
    said["after-1"]["machines"]["strict"]["get"]["waiting"] = "it did not come back"


def one_lost_its_protection(said):
    said["after-3"]["machines"]["stays"]["get"]["waiting"] = NOT_KEPT


def one_was_never_protected(said):
    said["before"]["machines"]["lost"]["get"]["waiting"] = NOT_KEPT


def one_is_called_stopped(said):
    said["after-3"]["machines"]["strict"]["get"]["phase"] = "stopped"


def a_file_is_there(said):
    said["after-2"]["files"] = ["stays.json"]


def exec_does_not_work(said):
    said["after-3"]["machines"]["lost"]["inside"] = {"code": 1, "out": [], "err": "no answer"}


def one_connection_was_cut(said):
    said["answers"]["strict"][-1]["end"] = "ConnectionResetError: reset"


def an_answer_is_missing(said):
    del said["answers"]["plain"][250]


def one_was_silent_during_a_restart(said):
    began, over = (at * 1_000_000 for at in STEPS["again"])
    for line in said["answers"]["lost"]:
        if line["ns"] > began:
            line["ns"] += over - began


def the_server_crashed(said):
    said["after-3"]["boot"] = "new"


def it_is_on_another_worker(said):
    said["after-2"]["machines"]["lost"]["get"]["on"] = "worker-1"


@pytest.mark.parametrize("fault", [
    a_restart_failed, one_restart_was_none, the_worker_ended_once_more_by_itself, the_worker_ended_between_two_restarts,
    there_were_only_two, one_was_ended_and_started_from_its_disk, the_same_number_is_another_monitor, one_has_two_monitors,
    one_is_refused, one_lost_its_protection, one_was_never_protected, one_is_called_stopped, a_file_is_there, exec_does_not_work,
    one_connection_was_cut, an_answer_is_missing, one_was_silent_during_a_restart, the_server_crashed, it_is_on_another_worker])
def test_one_fault_while_the_worker_is_started_again_is_enough(tmp_path, fault):
    said = good_restarts()
    fault(said)
    assert judged(tmp_path, said) in (1, 2)


@pytest.mark.parametrize("name", ["caller-plain.jsonl", "restart-2.json", "after-3.json", "steps.txt", "protected.json"])
def test_a_round_with_restarts_that_did_not_keep_all_is_not_complete(tmp_path, name):
    judged(tmp_path, good_restarts())
    (tmp_path / name).unlink()
    assert worker.check(tmp_path) == 2


@pytest.mark.parametrize("name", ["again.json", "steps.txt", "worker.txt", "caller.jsonl", "faults.txt"])
def test_a_round_that_did_not_keep_all_is_not_complete(tmp_path, name):
    judged(tmp_path, good())
    (tmp_path / name).unlink()
    assert worker.check(tmp_path) == 2


@pytest.mark.parametrize("good", [good_crash, good_restarts])
def test_machines_that_do_not_fit_the_kept_region_together_say_nothing(tmp_path, good):
    said = good()
    said["before"]["machines"]["plain"]["get"]["shape"]["memory"] = 768 << 20
    assert judged(tmp_path, said) == 2
    said = good()
    said["before"]["room"] = {}
    assert judged(tmp_path, said) == 2


def test_a_log_without_a_line_is_not_a_log(tmp_path):
    judged(tmp_path, good())
    (tmp_path / "worker.txt").write_text("-- No entries --\n")
    assert worker.check(tmp_path) == 2
