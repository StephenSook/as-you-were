# SPDX-License-Identifier: Apache-2.0
"""The runs of results/broken-pages, unpacked and judged again, and what the page there says of them: the hardware calls a page of a
machine broken, and the server's Linux gets over that, or not, or crashes later."""
import json
from pathlib import Path
import re

import pytest

import cluster_sum
import died
import died_sum
import page as broken_page
from test_hardware_refusal import MACHINE_CHECK, change_the_last, machines_alone, other, said, without, without_the_ninth
from witness import Violation

RECORDED = Path(__file__).resolve().parents[2] / "results/broken-pages"
KINDS = {"ours-words": ("read", "read-panic", "found-panic", "kernel"), "plain-words": ("read",), "plain": ("read",)}
FIRST = [f"{of}-{way}-{n}" for n in (1, 2) for of, ways in KINDS.items() for way in ways]
BROKE_OFF = "ours-words-read-panic-2"  # The test had reset the server. The run has no page.json.
# With the repaired test: once to see whether it works, and once in a list of its own.
TRY, AGAIN = "ours-words-read-panic-try", "ours-words-read-panic-3"
JUDGED = [name for name in (*FIRST, TRY, AGAIN) if name != BROKE_OFF]
WHAT = {"read": "the page, as read by its own machine", "read-panic": "the same, and then the server's Linux crashes",
        "found-panic": "the page, found by the hardware and not read yet. Then the server's Linux crashes",
        "kernel": "the page, as read by the server's own Linux"}


def way_of(name):
    return name.removeprefix("ours-words-").removeprefix("plain-words-").removeprefix("plain-").rsplit("-", 1)[0]


def unpacked(name, place):
    return cluster_sum.unpack(RECORDED / f"{name}.tar.xz", place, died_sum.MARK)


def recorded(run):
    """What page.json says, after the files of the callers and the console were asked too. In AGAIN the processor was in Linux' own code
    when QEMU reported the read, so Linux took it for one of its own. That is what `kernel` is about, and it is judged as such."""
    told, control = json.loads((run / "page.json").read_text()), died_sum.rows(run / "control.jsonl")
    before, after = (died_sum.owners(without_the_ninth(row), run) for row in (control[0], control[-1]))
    machines = [died_sum.machine(run, i, before[i], after[i], 0) for i in range(died.MACHINES)]
    for m, t in zip(machines, told["machines"], strict=True):
        assert {k: v for k, v in t.items() if k != "silent_s"} == {k: m[k] for k in t if k != "silent_s"}
        assert abs(m["silent_s"] - t["silent_s"]) <= 1.5
    machines_alone(run, [m["machine"] for m in machines if m["went_on"]])
    last, ours, way = (run / "last-words.txt").read_text(), run.name.startswith("ours"), way_of(run.name)
    dies = way == "kernel" or run.name.startswith("plain-read") or run.name == AGAIN  # Linux does not get over the error.
    assert (told["case"], told["takeover"], told["recovers"], told["panicked"]) == (way, ours, not run.name.startswith("plain-read"), dies)
    assert broken_page.STATUS.findall(last) == [tuple(line) for line in told["log"]] and ("Kernel panic" in last.split("die: ")[0]) == dies
    assert (broken_page.OWN_READ in last, "die: planted by a test: interrupt" in last) == (told["own_read"], told["planted"])
    listed = f"(0x{int(told['page'], 16) << 12:x}): it is not given out again"  # Of our module, when it is told of the page.
    assert ("virtax_host: the hardware gave up on page" in last and listed in last) == (ours and not dies)
    if ours:
        why = [MACHINE_CHECK] * dies
        assert told["looks"] == dict(refused=why, unclear=[], told=why)
        assert said(run) == told["looks"] if told["planted"] or dies else not said(run)["refused"]
    assert broken_page.as_it_should_be(told) == (run.name != AGAIN)
    assert run.name != AGAIN or broken_page.as_it_should_be(dict(told, case="kernel"))
    return told


@pytest.fixture(scope="module")
def runs(tmp_path_factory):
    place = tmp_path_factory.mktemp("unpacked")
    return {name: unpacked(name, place / name) for name in (*FIRST, TRY, AGAIN)}


@pytest.fixture(scope="module")
def page():
    return (RECORDED / "README.md").read_text()


def row_of(name, told):
    """A line of the page's table."""
    here = [m for m in told["machines"] if m["on"] == died_sum.HIT]
    ended, went_on = bool(told["ended"]), sum(m["went_on"] for m in here)
    fifth = "was ended" if ended else "went on" if not told["panicked"] else "started from its disk"
    if fifth == "started from its disk" and "started again from its disks" not in told["its_words"][-1].get("waiting", ""):
        fifth = "runs again"  # With virtax alone nothing says how.
        assert not told["takeover"] and told["its_phase"] == "running"
    times = sorted(m["silent_s"] for m in here)
    silent = f"{times[0]} to {times[-1]} s" if times[0] != times[-1] else f"{times[0]} s"
    got = "it was not looked at: everything started again" if told["panicked"] else (
        f"no, {told['fill'][-1]['machines']} new ones were made")
    what = WHAT[told["case"]] if name != AGAIN else WHAT["read"] + ". But the processor was in Linux' own code just then"
    return (f"| `{name}` | {what} | {fifth} | {went_on} went on" + (", 4 started from their disks" if not went_on else "")
            + f" | {silent} | {got} |")


def test_each_archive_is_a_run_of_a_list_and_has_its_end():
    archives = {path.name.removesuffix(".tar.xz") for path in RECORDED.glob("*.tar*")}
    assert archives == {*FIRST, TRY, AGAIN}
    for file, names in ("orders-1.txt", FIRST), ("orders-2.txt", [AGAIN]):
        ends = dict(re.findall(r"^  [\d:]{8} (\S+) ended with (\d+)$", (RECORDED / file).read_text(), re.M))
        assert {name.replace("/", "-"): end for name, end in ends.items()} == {
            name: str(int(name in (BROKE_OFF, AGAIN))) for name in names}


@pytest.mark.parametrize("name", JUDGED)
def test_a_run_is_judged_again_and_stands_on_the_page(runs, page, name):
    assert row_of(name, recorded(runs[name])) in page.splitlines()


def test_the_page_has_a_line_for_each_run_and_no_other(page):
    rows = [line.split("`")[1] for line in page.splitlines() if re.match(r"\| `(ours|plain)-", line)]
    assert rows == [*FIRST, TRY, AGAIN]


def told_by(runs):
    return {name: json.loads((runs[name] / "page.json").read_text()) for name in JUDGED}


def between(numbers, form="{:g}"):
    return " to ".join(form.format(number) for number in (min(numbers), max(numbers)))


def test_what_the_page_says_of_several_runs_at_once(runs, page):
    told, second = told_by(runs), {name for name in JUDGED if "panic" in name and name != AGAIN}
    last = {name: found["fill"][-1] for name, found in told.items() if found["fill"]}
    ours = [look for name, look in last.items() if name.startswith("ours")]
    assert {look["machines"] for look in ours} == {4} and {sum(look["beside"]) for look in ours} == {16}
    assert f"After them {between([look['free_mib'] for look in ours])} MiB of the kept memory were left, all 16 pages" in page
    beside = [sum(last[f"plain-words-read-{n}"]["beside"]) for n in (1, 2)]
    assert all(last[f"plain-words-read-{n}"]["free_mib"] is None for n in (1, 2))
    assert "of the 16 pages beside the broken one {} had an owner in one run and {} in the other".format(*beside) in page
    # The machines on the other server, where nothing happened.
    others = [m["silent_s"] for found in told.values() for m in found["machines"] if m["on"] != died_sum.HIT]
    assert len(others) == 4 * len(JUDGED) and f"The four machines on the other server had no answer for {between(others)} s too" in page
    # The one that was ended, and its owner's order.
    starts = [(found["its_new_start"], found["asked_ns"]) for found in told.values() if found["ended"]]
    assert len(starts) == 6 and all([step["order"] for step in steps] == ["start"] for steps, _ in starts)
    asked = [(steps[0]["asked_ns"] - at) / died.SEC for steps, at in starts]
    ran = [(steps[0]["ran_ns"] - steps[0]["asked_ns"]) / died.SEC for steps, _ in starts]
    assert f"its start {between(asked, '{:.0f}')} s after the first report, and its program ran {between(ran, '{:.0f}')} s later" in page
    # After the crash of a Linux that had known a broken page nothing is ready for the next one.
    for name in JUDGED:
        if name.startswith("ours"):
            status = (runs[name] / "raise-status.txt").read_text()
            pages = 2 if "read-panic" in name else 1
            assert (f"NOT PROTECTED: {pages} pages of the dead Linux' memory were broken, and which memory is broken is not known here"
                    in status) == (name in second), name
    assert len(second) == 4 and all(told[name]["times"] == (2 if "read-panic" in name else 1) for name in second)
    assert not any(told[name]["its_page"] for name in second)


def test_the_try_has_its_own_times_and_tests():
    began, ended = (RECORDED / "order-try.txt").read_text().splitlines()
    tests, = set(re.findall(r"with the tests of commit (\w{40})", (RECORDED / "orders-2.txt").read_text()))
    assert f"ours-words/read-panic begins, uncounted, tests of {tests}," in began and ended.endswith("ours-words/read-panic ended with 0")


def test_the_run_that_broke_off_says_nothing(runs):
    run = runs[BROKE_OFF]
    assert not (run / "page.json").exists()
    assert "Previous MCE still in progress, raising triple fault" in (RECORDED / "read-panic-2.txt").read_text()
    for i in range(died.MACHINES):  # Those of server 3 have another start, for the test had reset it.
        boots = {row["boot"] for row in died_sum.rows(run / f"{i}.jsonl") if row["boot"]}
        assert len(boots) == (2 if i % 4 >= 2 else 1), i


@pytest.mark.parametrize("name,file,word,change,kind", [
    ("ours-words-read-1", "3/guest.jsonl", '"chain"', other("chain", "0" * 64), Violation),
    ("ours-words-kernel-1", "next-words.txt", "NOT GOING ON", without("NOT "), AssertionError),
    ("ours-words-kernel-2", "last-words.txt", "in kernel context", without("kernel "), AssertionError),
    ("plain-read-1", "2.jsonl", '"boot"', other("boot", "0" * 36), AssertionError)])
def test_one_other_line_is_seen(tmp_path, name, file, word, change, kind):
    run = unpacked(name, tmp_path / "run")
    recorded(run)
    change_the_last(run, file, word, change)
    with pytest.raises(kind):
        recorded(run)


@pytest.mark.parametrize("edit", [
    lambda told: told["fill"][-1].update(has=[1234]), lambda told: told.update(marked_later=False),
    lambda told: told["ended"].append(4711), lambda told: told["still"].__setitem__(2, False)])
def test_a_page_that_a_new_machine_got_or_that_nobody_wrote_down_is_seen(tmp_path, edit):
    run = unpacked("ours-words-read-2", tmp_path / "run")
    told = recorded(run)
    edit(told)
    (run / "page.json").write_text(json.dumps(told))
    with pytest.raises(AssertionError):
        recorded(run)
