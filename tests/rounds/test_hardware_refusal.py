# SPDX-License-Identifier: Apache-2.0
"""The archives of results/hardware-refusal, unpacked and judged again: rounds with a build that looks at what ended Linux,
and one with the release beside them. What the page says of them has to be what comes out, and one other line in
their files has to be seen."""
import json
from pathlib import Path
import re

import pytest

import cluster_sum
import died
import died_alone
import died_sum
import judge
import page as broken_page
from test_machine_check import CONSOLE, OF_A_MACHINE, OTHER, other
from witness import Violation

RECORDED = Path(__file__).resolve().parents[2] / "results/hardware-refusal"
REFUSAL = re.compile(r"^raise-first: NOT GOING ON: (.+)$", re.M)
UNCLEAR = re.compile(r"^raise-first: (what ended the dead Linux is not known: .+)$", re.M)
REPORTED = "Kernel panic - not syncing: Fatal local machine check"
MACHINE_CHECK = "an error of the hardware ended the dead Linux (machine check)"
FIRMWARE = "an error of the hardware ended the dead Linux (GHES: Fatal hardware error)"
NMI = "what ended the dead Linux is not known: it ended for an NMI, which can be a person's order or an error of the hardware"
# Each round of the page's table: a word of how Linux ended, how many of the four machines went on, why nothing went on, and
# what our second Linux did not know of the end.
ROUNDS = {
    "red-hardware-1": (REPORTED, 4, [], []),
    "ours-hardware-1": (REPORTED, 0, [MACHINE_CHECK], []),
    "ours-hardware-2": (REPORTED, 0, [MACHINE_CHECK], []),
    "ours-firmware-1": ("Kernel panic - not syncing: GHES: Fatal hardware error", 0, [FIRMWARE], []),
    "ours-nmi-1": ("Kernel panic - not syncing: NMI: Not continuing", 4, [], [NMI]),
    "ours-interrupt-1": ("BUG: kernel NULL pointer dereference", 4, [], []),
    "ours-stack-1": ("stack guard page was hit", 4, [], [])}
# They broke off before page.py wrote a verdict: how many of five machines our second Linux says went on.
NO_VERDICT = {"ours-words-kernel-1": 5, "ours-words-read-panic-1": 4}
# The same two once more, with a repaired test: how Linux ended, how many of the four with a caller went on, and why nothing did.
PAGES = {
    "ours-words-kernel-2": (REPORTED, 0, [MACHINE_CHECK]),
    "ours-words-read-panic-2": ("BUG: kernel NULL pointer dereference", 4, [])}
# The program of the machine with the page ends just as the server crashes. Our test was wrong in the first of the two.
AT_ONCE = ("ours-words-read-at-once-1", "ours-words-read-at-once-2")
BROKEN = PAGES | dict.fromkeys(AT_ONCE, ("BUG: kernel NULL pointer dereference", 4, []))
ALONE, FIRST = "ours-alone-1", "interrupt"  # Server 1, and the one of its three deaths that was played.
ALL_THREE = "ours-alone-2"  # Server 1 once more, with all three.


def unpacked(name, place):
    mark = f"{FIRST}/alone.json" if name in (ALONE, ALL_THREE) else died_sum.MARK
    return cluster_sum.unpack(RECORDED / f"{name}.tar.xz", place, mark)


def said(root):
    """What our second Linux said of the end of the first one, and which of that `raise status` told a person later."""
    after, status = ((root / name).read_text() for name in ("next-words.txt", "raise-status.txt"))
    looks = dict(refused=REFUSAL.findall(after), unclear=UNCLEAR.findall(after))
    return dict(looks, told=[why for whys in looks.values() for why in whys if why in status])


def machines_alone(run, those):
    """The machine's own files, for each that did not start again."""
    for i in those:
        r = judge.Round(run / str(i))
        r.meta, r.case = {"schema": judge.SCHEMA}, "live"
        for check in OF_A_MACHINE:
            check(r)


def as_recorded(run):
    """The outcome that the page tells of a round of its table."""
    end, many, refused, unclear = ROUNDS[run.name]
    found = died_sum.judge(run)
    machines_alone(run, [m["machine"] for m in found["machines"] if m["went_on"]])
    for on, went_on in ((died_sum.HIT, many == 4), ("worker-2", True)):
        here = [m for m in found["machines"] if m["on"] == on]
        assert [(m["went_on"], m["starts"], m["marker"], m["then_on"], m["phase"]) for m in here] == [
            (went_on, 1 if went_on else 2, True, on, "running")] * 4
    assert end in (run / "last-words.txt").read_text()
    assert said(run) == found["looks"] == dict(refused=refused, unclear=unclear, told=refused + unclear)
    wake = died_sum.rows(run / "wakes.jsonl")[-1]
    assert (wake["went_on"], wake["reasons"], wake.get("unclear")) == (many == 4, refused, *(unclear or [None]))
    return found, wake.get("looked_us")


def without_the_ninth(control):
    """What virtax said of the eight machines with a caller. The ninth is the one with the page."""
    machines = control["said"]["ctl-1"]["machine"]
    eight = [m for m in machines if not (m["name"] or "").endswith(f"-{died.MACHINES + 1}")]
    assert len(eight) == len(machines) - 1
    return dict(said={"ctl-1": dict(machine=eight)})


def page_as_recorded(run):
    """The outcome that the page tells of a round with a broken page. Its machines are judged from their callers' files."""
    end, many, refused = BROKEN[run.name]
    told, control = json.loads((run / "page.json").read_text()), died_sum.rows(run / "control.jsonl")
    before, after = (died_sum.owners(without_the_ninth(row), run) for row in (control[0], control[-1]))
    machines = [died_sum.machine(run, i, before[i], after[i], 0) for i in range(died.MACHINES)]
    for m, t in zip(machines, told["machines"], strict=True):
        assert {k: v for k, v in t.items() if k != "silent_s"} == {k: m[k] for k in t if k != "silent_s"}
        assert abs(m["silent_s"] - t["silent_s"]) <= 1.5
    machines_alone(run, [m["machine"] for m in machines if m["went_on"]])
    here = [m for m in machines if m["on"] == died_sum.HIT]
    assert [(m["went_on"], m["starts"], m["marker"], m["then_on"]) for m in here] == [
        (many == 4, 1 if many else 2, True, died_sum.HIT)] * 4
    last = (run / "last-words.txt").read_text()
    assert end in last and broken_page.STATUS.findall(last) == [tuple(line) for line in told["log"]]
    assert (broken_page.OWN_READ in last, "die: planted by a test: interrupt" in last) == (told["own_read"], told["planted"])
    assert said(run) == told["looks"] == dict(refused=refused, unclear=[], told=refused)
    wake = died_sum.rows(run / "wakes.jsonl")[-1]
    assert (wake["went_on"], wake["reasons"], wake["unclear"]) == (many == 4, refused, None)
    assert broken_page.as_it_should_be(told)
    return dict(told, machines=machines), wake["looked_us"]


def deaths(root):
    """The three deaths of server 1, each with the microseconds of its look."""
    assert {path.name for path in root.iterdir()} == set(died_alone.WAYS)
    found = {}
    for way in died_alone.WAYS:
        one, wake = json.loads((root / way / "alone.json").read_text()), died_sum.rows(root / way / "wakes.jsonl")[-1]
        assert one["way"] == way and died_alone.as_expected(one) and said(root / way) == one["looks"]
        fault = "interrupt" if way == "unread" else way
        assert (one["planted"], one["named"]) == died.of_the_fault(fault, (root / way / "last-words.txt").read_text())
        assert (wake["keeps"], wake["went_on"], wake["reasons"]) == ("connections", one["second_linux"], one["looks"]["refused"])
        assert [wake["unclear"]] == (one["looks"]["unclear"] or [None])
        found[way] = one, wake["looked_us"]
    return found


@pytest.fixture(scope="module")
def roots(tmp_path_factory):
    place = tmp_path_factory.mktemp("unpacked")
    return {name: unpacked(name, place / name) for name in (*ROUNDS, *NO_VERDICT, *BROKEN, ALONE, ALL_THREE)}


@pytest.fixture(scope="module")
def page():
    return (RECORDED / "README.md").read_text()


def test_each_archive_is_a_round_of_the_list_and_each_has_its_end():
    archives = {path.name.removesuffix(".tar.xz") for path in RECORDED.glob("*.tar*")}
    assert archives == {*ROUNDS, *NO_VERDICT, *BROKEN, ALONE, ALL_THREE}
    first, second = (dict(re.findall(r"^  [\d:]{8} (\S+) ended with (\d+)$", (RECORDED / name).read_text(), re.M))
                     for name in ("orders.txt", "orders-2.txt"))
    # The release is asked for what only the later build does. The last entry has the end of server 1 after it.
    wrong = {"red-hardware-1", "ours-hardware-2", *NO_VERDICT}
    assert {name.replace("/", "-"): end for name, end in first.items()} == {
        name: str(int(name in wrong)) for name in (*ROUNDS, *NO_VERDICT)}
    assert {name.replace("/", "-"): end for name, end in second.items()} == dict.fromkeys((*PAGES, ALL_THREE), "0")


def test_the_rounds_of_the_table_are_judged_again(roots, page):
    found = {name: as_recorded(roots[name]) for name in ROUNDS}
    died_sum.once({name: one for name, (one, _) in found.items()} | {name: page_as_recorded(roots[name])[0] for name in BROKEN})
    rows = [re.split(r" *\| *", line.strip("| ")) for line in page.splitlines() if line.startswith("| `")]
    before = None
    for name, (one, _) in found.items():
        (_, _, machines, words, silent), = [row for row in rows if row[0].startswith(f"`{name}`")]
        _, many, refused, unclear = ROUNDS[name]
        assert machines.startswith(f"{many} went on")
        words = before if words == "the same" else words
        assert words == (f'"{(refused + unclear)[0]}"' if refused + unclear else "nothing")
        told = json.loads((roots[name] / "way.json").read_text())["machines"]
        times = [m["silent_s"] for m in told if m["on"] == died_sum.HIT]
        assert silent == f"{min(times)} to {max(times)} s"
        before = words


def test_the_two_rounds_with_a_broken_page(roots, page):
    rows = [re.split(r" *\| *", line.strip("| ")) for line in page.splitlines() if line.startswith(tuple(f"| `{name}`" for name in PAGES))]
    assert [row[0].strip("`") for row in rows] == list(PAGES)
    for name, (_, _, machines, words, silent) in zip(PAGES, rows):
        found, _ = page_as_recorded(roots[name])
        _, many, refused = PAGES[name]
        assert machines.startswith(f"{many} went on") and words == (f'"{refused[0]}"' if refused else "nothing")
        times = [t["silent_s"] for t in json.loads((roots[name] / "page.json").read_text())["machines"] if t["on"] == died_sum.HIT]
        assert silent == f"{min(times)} to {max(times)} s"
    # The one with the page: started from its disks in the first, and ended before the panic in the second.
    kernel, panic = (json.loads((roots[name] / "page.json").read_text()) for name in PAGES)
    assert kernel["its_phase"] == "running" and MACHINE_CHECK in kernel["its_words"][-1]["waiting"]
    assert "started again from its disks" in kernel["its_words"][-1]["waiting"]
    lines = (roots["ours-words-read-panic-2"] / "last-words.txt").read_text().splitlines()
    times = [float(line[1:].split("]")[0]) for line in lines if "Memory failure: " in line]
    assert len(times) == panic["times"] == 2 and f"it was reported twice, {times[1] - times[0]:.1f} s apart" in page
    assert "the hardware gave up on page" in "\n".join(lines)
    last = panic["fill"][-1]
    assert (last["machines"], last["free_mib"], last["beside"], last["has"]) == (4, 119, [True] * 16, [])


def test_what_virtax_said_of_the_machine_whose_program_had_ended(roots, page):
    found = json.loads((roots["ours-words-read-panic-2"] / "page.json").read_text())
    crashed, words = found["crashed_ns"], found["its_words"]
    stopped = [row for row in words if row["phase"] == "stopped"][0]
    assert f"{(crashed - stopped['at_ns']) / died.SEC:.1f} s before the crash virtax already called it stopped" in page
    first, stop, second = found["its_new_start"]
    assert [step["order"] for step in (first, stop, second)] == ["start", "stop --force --wait", "start"]
    assert f"started it {(first['asked_ns'] - crashed) / died.SEC:.0f} s after the crash" in page
    # The test looked on server 3 only. What it wrote is told as its fault.
    assert first["ran_ns"] is second["ran_ns"] is None and "That was a fault of the test." in page
    later = []
    for step in (first, second):
        row = next(row for row in words if row["phase"] == "running" and row["at_ns"] > step["asked_ns"])
        assert row["on"] == "worker-2"
        later.append((row["at_ns"] - step["asked_ns"]) / died.SEC)
    assert f"called it running {later[0]:.0f} s later" in page and f"virtax called it running after {later[1]:.0f} s" in page


def test_the_program_that_ends_just_as_the_server_crashes(roots, page):
    part = page[page.index("**The program of the machine with the broken page ends just as the server crashes.**"):]
    rows = [re.split(r" *\| *", line.strip("| ")) for line in part.splitlines() if line.startswith("| `ours-words-read-at-once-")]
    words = (RECORDED / "words.txt").read_text()
    later, reasons = [], []
    for name, (round_, machines, silent, fifth) in zip(AT_ONCE, rows, strict=True):
        found, _ = page_as_recorded(roots[name])
        told = json.loads((roots[name] / "page.json").read_text())["machines"]
        went_on = [m["silent_s"] for m in told if m["on"] == died_sum.HIT]
        assert round_ == f"`{name}`" and machines == f"{len(went_on)} went on" and len(went_on) == 4
        assert silent == f"{min(went_on)} to {max(went_on)} s" and fifth == "did not go on"
        ours = words.split(f"{name}, what the Linux that died wrote of its end:\n", 1)[1].split("\n\n", 1)[0]
        assert re.search(r"machine \S+ does NOT go on: the crash wrote nothing down about machine", ours), name
        assert "did not go on: the crash wrote nothing down about machine" in ours
        assert "NOT PROTECTED: 2 pages of the dead Linux' memory were broken, and which memory is broken is not known here" in ours
        nodes = broken_page.why_after(found).values()
        assert len(nodes) == 3 and all(node["in_time"] for node in nodes) and broken_page.waited_for_its_owner(found)
        reasons.append("{} to {} s".format(*(edge(node["why_s"] for node in nodes) for edge in (min, max))))
        _, _, last = found["its_new_start"]
        assert last["on"] == "worker-2"
        later.append(f"{(last['ran_ns'] - last['asked_ns']) / died.SEC:.1f} s")
    assert f"Its program ran {' and '.join(later)} after the order to start, on the other server" in part
    assert "It was there {} after the crash in the first round and {} in the second".format(*reasons) in part
    # The reason as the first round has it. Another machine has another name.
    waiting = {row["waiting"] for row in json.loads((roots[AT_ONCE[0]] / "page.json").read_text())["its_nodes"]["ctl-1"] if row.get("waiting")}
    assert len(waiting) == 1 and f'"{waiting.pop()}"' in part


def test_the_three_deaths_of_server_1(roots, page):
    found = deaths(roots[ALL_THREE])
    table = page[page.index("| What ended Linux on server 1 |"):].split("\n\n")[0].splitlines()[2:]
    for (one, _), row in zip(found.values(), table, strict=True):
        _, _, went_on, words, _ = re.split(r" *\| *", row)
        assert went_on.startswith("went on" if one["second_linux"] else "let nothing go on")
        told = one["looks"]["refused"] + one["looks"]["unclear"]
        assert told[0].startswith(words.split('"')[1]) if told else words == "nothing"
    times = [one["login_s"] for one, _ in found.values()]
    assert f"{min(times)} to {max(times)} s after each crash" in page
    assert "Look at the server's hardware: " in (roots[ALL_THREE] / "unread/raise-status.txt").read_text()


def test_the_first_death_of_server_1_and_the_time_of_a_look(roots, page):
    root = roots[ALONE]
    one, wake = json.loads((root / FIRST / "alone.json").read_text()), died_sum.rows(root / FIRST / "wakes.jsonl")[-1]
    assert (one["server"], one["way"], one["second_linux"], one["works"]) == (1, FIRST, True, True)
    assert said(root / FIRST) == one["looks"] == dict(refused=[], unclear=[], told=[]) and wake["went_on"]
    assert "raise-first: it went on in a second Linux\n" in (root / FIRST / "next-words.txt").read_text()
    # The second death broke off before anything was written, and the third did not begin.
    assert {path.name: len(list(path.iterdir())) > 0 for path in root.iterdir()} == {FIRST: True, "unread": False}
    looks = {name: as_recorded(roots[name])[1] for name in ROUNDS}
    assert looks.pop("red-hardware-1") is None
    looks = [*looks.values(), wake["looked_us"], *(page_as_recorded(roots[name])[1] for name in BROKEN),
             *(us for _, us in deaths(roots[ALL_THREE]).values())]
    looks = [us / 1000 for us in looks]
    assert len(looks) == 12 + len(AT_ONCE) and f"**The look took {min(looks):.2f} to {max(looks):.2f} ms**" in page


def test_the_two_without_a_verdict_have_none(roots, page):
    for name, many in NO_VERDICT.items():
        root = roots[name]
        assert not (root / "page.json").exists() and not (root / "way.json").exists()
        machines_alone(root, range(died.MACHINES))
        after = (root / "next-words.txt").read_text()
        assert f"raise-first: it went on in a second Linux with {many} of 5 machines" in after
        assert not REFUSAL.search(after) and not UNCLEAR.search(after)
        last = died_sum.rows(root / "control.jsonl")[-1]
        assert last["guests"] == {"worker-2": 4, died_sum.HIT: many} and len(last["said"]) == 3
        for told in last["said"].values():
            assert len([m for m in told["machine"] if m.get("on") == died_sum.HIT]) == 5
        assert f"- `{name}`: " in page
    assert "does NOT go on: the crash wrote nothing down about machine" in after


def without(word):
    return lambda line: line.replace(word, "")


# As in test_machine_check.py: a judge that knows of these looks sees it before the page is asked.
LOOKS = (AssertionError, ValueError), "way.json says something else of what our second Linux saw|"
# The round, its file, a word of the last line that has it, the other line, and what says so.
CHANGED = {
    "the start marker of a machine that went on": (
        "ours-nmi-1", "2.jsonl", '"boot"', other("boot", "0" * 36), ValueError, OTHER),
    "a third start of one that started again": (
        "ours-hardware-1", "2.jsonl", '"boot"', other("boot", "0" * 36), ValueError, OTHER),
    "the marker on the disk of one that started again": (
        "ours-firmware-1", "2.jsonl", '"disk"', other("disk", "0" * 64), ValueError, OTHER),
    "a number on an old connection": (
        "ours-interrupt-1", "3/guest.jsonl", '"chain"', other("chain", "0" * 64), Violation, "chain_or_challenge"),
    "how Linux ended": (
        "ours-stack-1", "last-words.txt", "page was hit", without("guard "), CONSOLE[0], CONSOLE[1] + "guard page"),
    "why nothing went on": (
        "ours-hardware-2", "next-words.txt", "NOT GOING ON", without("NOT "), LOOKS[0], LOOKS[1] + "refused"),
    "what is not known": ("ours-nmi-1", "next-words.txt", "is not known", without("not "), LOOKS[0], LOOKS[1] + "unclear"),
    "what a person is told": (
        "ours-hardware-1", "raise-status.txt", "machine check", without("machine "), LOOKS[0], LOOKS[1] + "told"),
    "a refusal of the release": (
        "red-hardware-1", "next-words.txt", "raise-first: the server's own",
        lambda _: "raise-first: NOT GOING ON: " + MACHINE_CHECK, LOOKS[0], LOOKS[1] + "refused"),
    "the server's own list of its wakes": (
        "ours-firmware-1", "wakes.jsonl", '"went_on"', other("went_on", True), AssertionError, "True")}


# The same for a round with a broken page.
CHANGED_PAGE = {
    "a third start of one that started again": (
        "ours-words-kernel-2", "2.jsonl", '"boot"', other("boot", "0" * 36), AssertionError, ""),
    "a number on an old connection": (
        "ours-words-read-panic-2", "3/guest.jsonl", '"chain"', other("chain", "0" * 64), Violation, "chain_or_challenge"),
    "why nothing went on": (
        "ours-words-kernel-2", "next-words.txt", "NOT GOING ON", without("NOT "), AssertionError, "refused"),
    "whose read it was": (
        "ours-words-kernel-2", "last-words.txt", "in kernel context", without("kernel "), AssertionError, ""),
    "a word of the hardware after a panic of Linux' own": (
        "ours-words-read-panic-2", "next-words.txt", "raise-first: the server's own",
        lambda _: "raise-first: NOT GOING ON: " + MACHINE_CHECK, AssertionError, "refused")}


@pytest.mark.parametrize("what", CHANGED_PAGE)
def test_one_other_line_of_a_round_with_a_broken_page_is_seen(tmp_path, what):
    name, *changed = CHANGED_PAGE[what]
    run = unpacked(name, tmp_path / "run")
    page_as_recorded(run)
    change_the_last(run, *changed[:3])
    with pytest.raises(changed[3], match=changed[4]):
        page_as_recorded(run)


def test_a_page_that_a_new_machine_got_is_seen(tmp_path):
    run = unpacked("ours-words-read-panic-2", tmp_path / "run")
    told = json.loads((run / "page.json").read_text())
    told["fill"][-1]["has"] = [1234]
    (run / "page.json").write_text(json.dumps(told))
    with pytest.raises(AssertionError):
        page_as_recorded(run)


def change_the_last(run, file, word, change):
    lines = (run / file).read_text().split("\n")
    at = max(n for n, line in enumerate(lines) if word in line)
    was, lines[at] = lines[at], change(lines[at])
    assert lines[at] != was
    (run / file).write_text("\n".join(lines))


@pytest.mark.parametrize("what", CHANGED)
def test_one_other_line_is_seen(tmp_path, what):
    name, file, word, change, kind, says = CHANGED[what]
    run = unpacked(name, tmp_path / "run")
    as_recorded(run)
    change_the_last(run, file, word, change)
    with pytest.raises(kind, match=says):
        as_recorded(run)
