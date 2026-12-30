# SPDX-License-Identifier: Apache-2.0
"""The judge of protected_cases.py against output that is made up here: a good round, and the same with one thing wrong."""
import copy
import hashlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import protected_cases as cases  # noqa: E402

S = 1_000_000_000
PLAN = json.loads(cases.PLAN.read_text())
NAMES = [one["name"] for one in PLAN["cases"]]
# Each case has 40 seconds here: it is ordered at the first, the order returns a second later, and it is over after 30.
ORDERED = {name: 100 + 40 * number for number, name in enumerate(NAMES)}
WHERE = {name: "to" if number < 7 else "from" for number, name in enumerate(NAMES)}
STATE = dict(boot="b", before="a", after_a_crash=True, loaded="1", told="{}", switch=None, worker="active", raise_is_there=True,
             monitors="1", web="running")
STATES = {
    "silent": dict(silent="stopped", wanted="running"), "firmware": dict(firmware="running"), "plugged": dict(disks=1),
    "worker_gone": dict(worker="inactive"), "switched_off": dict(switch="off", loaded="0"), "switched_on": dict(before="b"),
    "not_looked": dict(told=None), "without": dict(raise_is_there=False, loaded="0"),
}


def shown(case, control, says=None, code=0):
    says = case["says"] if says is None else says
    line = f"     Protected: {says.replace('{s}', '3')}\n" if says else ""
    return dict(ns=0, control=control, code=code, text=f"          Name: worker-2\n{line}        Memory: 2 GiB\n")


def answer(second, control, word, machines=1, ago=1, error=None):
    said = dict(answer=word, because=[], machines=machines, unprotected=[], askedMsAgo=ago * 1000) if word else None
    return dict(ns=int(second * S), control=control, of=3, took=0.1, error=error, protection=said)


def word_of(name, second):
    """What is true in this case at this second after its order."""
    case = next(one for one in PLAN["cases"] if one["name"] == name)
    if case["says"] is None:
        return None
    word = case["says"].split(",")[0].split(" (")[0].replace("not known", "not-known")
    return "not-known" if second < 5 and word != "yes" or second < 3 else word


def good():
    files = {"cases": [], "answers-to": [], "answers-from": [], "status-to": [], "status-from": [], "meta": {}, "faults": ""}
    for case in PLAN["cases"]:
        name, at, where = case["name"], ORDERED[case["name"]], WHERE[case["name"]]
        three = [shown(case, control) for control in (1, 2, 3)]
        files["cases"].append(dict(case=name, server=where, ordered=at * S, given=(at + 1) * S, over=(at + 30) * S,
                                   state={**STATE, **STATES.get(name, {})}, shown=[three, copy.deepcopy(three)]))
        for second in range(2, 30):
            files[f"answers-{where}"] += [answer(at + second + control / 10, control, word_of(name, second), case.get("machines", 1))
                                          for control in range(3)]
        ready = case["yes"] != cases.NEVER
        said = [f"NOT PROTECTED: {cases.OFF}, so this Linux ..."] if name == "switched_off" else ["x"]
        files[f"status-{where}"] += [dict(ns=(at + second) * S, boot="b", code=int(not ready), said=said) for second in range(0, 38, 2)
                                     if name != "not_looked"]
    return files


def names(files):
    return sorted({name for name, _ in cases.judge(files, PLAN)[0]})


def at(files, name):
    return next(one for one in files["cases"] if one["case"] == name)


def test_a_good_round_has_no_fault_and_shows_each_sentence():
    faults, numbers = cases.judge(good(), PLAN)
    assert faults == []
    assert numbers["shown"]["ready"] == ["yes (1 machine, asked 3 s ago)"] * 3 and numbers["shown"]["without"] == [None] * 3
    assert numbers["switched_off"]["yes"] == 0 and numbers["switched_off"]["no"] > 60 and numbers["switched_on"]["yes"] > 60
    assert numbers["calls_without_an_answer"] == {}


def test_the_plan_has_a_sentence_or_none_for_each_case_and_says_where_a_yes_may_be():
    assert set(NAMES) == set(cases.CAME_ABOUT) and len(NAMES) == len(set(NAMES))
    for case in PLAN["cases"]:
        assert case["yes"] in (cases.NEVER, cases.SINCE) and case["does"] and case["within"] > 0
        assert (case["says"] or "").startswith("yes") == (case["yes"] == cases.SINCE) == ("machines" in case)


@pytest.mark.parametrize("name", [one["name"] for one in PLAN["cases"] if one["yes"] == cases.NEVER])
@pytest.mark.parametrize("control", [0, 1, 2])
def test_one_yes_where_there_may_be_none_is_found_at_each_control_node(name, control):
    files = good()
    files[f"answers-{WHERE[name]}"].append(answer(ORDERED[name] + 20.05, control, "yes"))
    assert "wrong_yes" in names(files)


@pytest.mark.parametrize("name", [one["name"] for one in PLAN["cases"] if one["yes"] == cases.SINCE])
@pytest.mark.parametrize("ago, more", [(20, 0), (1, 1)])
def test_a_yes_from_before_the_order_or_for_another_number_of_machines_is_found(name, ago, more):
    files = good()
    machines = next(one["machines"] for one in PLAN["cases"] if one["name"] == name) + more
    files[f"answers-{WHERE[name]}"].append(answer(ORDERED[name] + 10.05, 1, "yes", machines, ago))
    assert names(files) == ["wrong_yes"]


def test_a_yes_that_was_shown_to_a_person_and_went_away_again_is_found():
    files = good()
    at(files, "switched_off")["shown"].insert(0, [shown({}, 1, "yes (1 machine, asked 1 s ago)"), shown({}, 2, ""), shown({}, 3, "")])
    assert names(files) == ["wrong_yes"]


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("control", [1, 2, 3])
def test_another_sentence_or_exit_code_at_one_control_node_is_found(name, control):
    case = next(one for one in PLAN["cases"] if one["name"] == name)
    for wrong in (shown(case, control, code=1), shown(case, control, "no, because x (asked 3 s ago)"),
                  shown(case, control, "" if case["says"] else "not known, because this server does not answer"),
                  *([shown(case, control, case["says"] + "; and more")] if case["says"] else [])):
        files = good()
        at(files, name)["shown"][-1][control - 1] = wrong
        assert names(files) == ["another_sentence"]


def test_a_yes_while_raise_says_no_on_the_server_is_found_between_the_cases_too():
    files = good()
    files["answers-to"].append(answer(ORDERED["worker_gone"] + 33.05, 1, "yes"))
    assert names(files) == ["yes_while_raise_says_no"]
    # Raise says something else a moment later: then nobody knows which of the two was so.
    for row in files["status-to"]:
        if row["ns"] == (ORDERED["worker_gone"] + 34) * S:
            row["code"] = 0
    assert names(files) == []


def test_an_answer_that_does_not_read_is_a_fault_with_its_text_and_a_node_that_is_down_is_none():
    files = good()
    files["answers-to"] += [answer(150 + second, 2, None, error="no route to host") for second in (0.5, 1.5)]
    assert names(files) == []
    calls = cases.judge(files, PLAN)[1]["calls_without_an_answer"]
    assert calls == {"no route to host": dict(calls=2, control_nodes=[3], first_s=50.5, last_s=51.5)}
    files["answers-to"].append(answer(150.7, 2, None, error="unread: 'yes'"))
    faults = cases.judge(files, PLAN)[0]
    assert [name for name, _ in faults] == ["unread"] and "unread: 'yes'" in faults[0][1]


@pytest.mark.parametrize("name, key, value", [
    ("ready", "web", "stopped"), ("ready", "loaded", "0"), ("silent", "silent", "running"), ("silent", "wanted", "stopped"),
    ("firmware", "firmware", "stopped"), ("plugged", "disks", 0), ("worker_gone", "worker", "active"), ("worker_gone", "monitors", "0"),
    ("switched_off", "after_a_crash", False), ("switched_off", "boot", "a"), ("switched_off", "switch", None),
    ("switched_off", "loaded", "1"), ("switched_off", "web", "stopped"), ("switched_on", "after_a_crash", False),
    ("switched_on", "boot", "c"), ("switched_on", "switch", "off"), ("switched_on", "loaded", "0"), ("switched_on", "web", "stopped"),
    ("not_looked", "boot", "a"), ("not_looked", "told", "{}"),
    ("not_looked", "raise_is_there", False), ("looked", "told", None), ("looked", "loaded", "0"), ("without", "boot", "a"),
    ("without", "raise_is_there", True), ("without", "loaded", "1"),
])
def test_a_case_that_did_not_come_about_shows_nothing(name, key, value):
    files = good()
    at(files, name)["state"][key] = value
    with pytest.raises(cases.Incomplete, match=f"{name} did not come about"):
        cases.judge(files, PLAN)


def test_a_missing_case_or_control_node_shows_nothing():
    files = good()
    files["cases"].pop()
    with pytest.raises(cases.Incomplete, match="not the cases of the plan"):
        cases.judge(files, PLAN)
    files = good()
    at(files, "ready")["shown"][-1].pop()
    with pytest.raises(cases.Incomplete, match="not every control node"):
        cases.judge(files, PLAN)
    files = good()
    files["answers-to"] = [row for row in files["answers-to"] if row["control"] != 1]
    with pytest.raises(cases.Incomplete, match="not every control node"):
        cases.judge(files, PLAN)


def test_a_case_in_which_raise_was_not_asked_shows_nothing():
    files = good()
    files["status-to"] = [row for row in files["status-to"] if not 0 < row["ns"] - ORDERED["silent"] * S < 30 * S]
    with pytest.raises(cases.Incomplete, match="silent raise was not asked"):
        cases.judge(files, PLAN)
    files = good()
    for row in files["status-to"]:
        row["said"] = ["NOT PROTECTED: another reason"]
    with pytest.raises(cases.Incomplete, match="did not say that it is switched off"):
        cases.judge(files, PLAN)


def write(folder, files, played_by=None, copied=None):
    folder.mkdir()
    here = cases.PLAN.read_bytes()
    files["meta"] = dict(plan=hashlib.sha256(played_by or here).hexdigest())
    (folder / cases.PLAN.name).write_bytes(copied or here)
    for name in cases.FILES:
        stem, kind = name.rsplit(".", 1)
        said = files[stem]
        text = said if kind == "txt" else json.dumps(said) if kind == "json" else "".join(json.dumps(one) + "\n" for one in said)
        (folder / name).write_text(text)
    (folder / "key-scan.json").write_text('{"key_scan": "checked"}')
    sums = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted(folder.iterdir()))
    (folder / "SHA256SUMS").write_text(sums)


def test_a_folder_is_judged_only_as_it_was_written_and_by_the_plan_that_is_here(tmp_path, capsys):
    write(tmp_path / "one", good())
    assert cases.check(tmp_path / "one") == 0
    assert "switched_off: no, because raise grow is switched off here" in capsys.readouterr().out
    # Still a good round by its content, and no longer the one that was written.
    at_one = tmp_path / "one" / "answers-to.jsonl"
    at_one.write_text(at_one.read_text().replace('"took": 0.1', '"took": 0.2', 1))
    assert cases.check(tmp_path / "one") == 2 and "was changed" in capsys.readouterr().out
    another = cases.PLAN.read_bytes().replace(b'"never"', b'"asked after the order"', 1)
    for name, plans in (("played", dict(played_by=another)), ("copied", dict(copied=another))):
        write(tmp_path / name, good(), **plans)
        assert cases.check(tmp_path / name) == 2 and "another plan" in capsys.readouterr().out
    files = good()
    files["faults"] = "a line of the console\n"
    write(tmp_path / "three", files)
    assert cases.check(tmp_path / "three") == 3
