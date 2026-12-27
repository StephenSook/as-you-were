# SPDX-License-Identifier: Apache-2.0
"""PLAYED, on Linux loopback: the round with dozens of machines, with three of them. Played are the server and virtax. The
machines' programs, their files and the callers are the real ones."""
import argparse
from contextlib import ExitStack, contextmanager
import json
from pathlib import Path
import re
import shutil
import tarfile
import threading

import pytest

import disks
import dozens
import dozens_judge
import run
from stand import Stand

SURVIVES = dict(away=1.5, takeover=True, lingers=0.1, boots=2)


class Played(disks.Shared, Stand):
    """The first one has the played server, and the others are machines on it."""

    def __init__(self, folder, first=None, **kind):
        self.server, self.others, self.waits = first or self, [], threading.Lock()
        self.first = first
        super().__init__(folder, **kind)
        if first:
            self.machine = "m-" + folder.name
            first.others.append(self)

    def create(self, owner):
        self.inspection()

    def call(self, action, *args, timeout=120):
        if action != "wait":
            return super().call(action, *args, timeout=timeout)
        with self.server.waits:  # Linux starts once, whoever waits for it.
            super().call(action, *args, timeout=timeout)
            self.server.after_crash = ""
        return ""

    def strike(self):
        said = super().strike()
        for other in self.others:
            other.dying = other.children[-1]
            if self.new:
                other.start()
        return said

    def described(self):
        return dict(id=self.machine, phase="running", waiting=self.waiting, memory=2**27, cpus=1)

    waiting = None


for its in "text", "boot", "began", "second_boot", "loaded", "after_crash", "extra":
    setattr(Played, its, property(lambda self, its=its: vars(self.server)["its " + its],
                                  lambda self, value, its=its: vars(self.server).update({"its " + its: value})))


def played(folder, crash=True, planted=lambda rigs: None, **kind):
    root = folder / "results" / "1-played"
    root.mkdir(parents=True)
    rigs, places = [], [folder / name for name in "abc"]
    with pytest.MonkeyPatch.context() as patch:
        patch.chdir(folder)
        for place in places:
            place.mkdir(0o700)
            rigs.append(Played(place, first=rigs[0] if rigs else None, **kind))
        planted(rigs)
        bound = places[0], dict(qemu_pid=1, start_ticks=1)
        patch.setattr(run, "target", lambda rig: bound)
        patch.setattr(run, "origin", lambda: ("0" * 40, True))
        patch.setattr(dozens, "LATER", 0)
        try:
            with ExitStack() as stack:
                dozens.play(root, argparse.Namespace(takeover=kind.get("takeover", False), crash=crash), stack, rigs, bound)
        finally:
            for rig in rigs:
                rig.stop()
    return root


@pytest.fixture(scope="session")
def survived(tmp_path_factory):
    return played(tmp_path_factory.mktemp("dozens"), **SURVIVES)


@pytest.fixture
def copy(survived, tmp_path):
    return Path(shutil.copytree(survived, tmp_path / "run"))


def test_every_machine_goes_on_and_has_its_own_silence(survived):
    said = dozens_judge.report(survived)
    assert (said["verdict"], said["reasons"], said["machines"], said["went_on"], said["not_on"]) == (
        "PASS", ["every_machine_went_on"], 3, 3, [])
    assert dozens_judge.expected(survived, said)
    rows = [json.loads(line) for line in (survived / "rounds.jsonl").read_text().splitlines()]
    assert said["silent_ms"] == {str(row["round"]): row["silence_ms"] for row in rows if row["case"] == "panic"}
    line, = dozens_judge.lines(said)
    assert f"{min(said['silent_ms'].values()):,} ms at the shortest" in line
    memory = [json.loads(line) for line in (survived / "memory.jsonl").read_text().splitlines()]
    assert [row["when"] for row in memory] == ["empty", "before", "after", "later"]
    orders = [json.loads(line) for name in "abc" for line in (survived.parents[1] / name / "orders.jsonl").read_text().splitlines()]
    assert len(orders) == len({order["event_id"] for order in orders}) == 3
    later = [json.loads(line) for line in (survived / "later.jsonl").read_text().splitlines()]
    assert [(row["round"], row["word_ok"], row["waiting"]) for row in later] == [(1, True, None), (2, True, None), (3, True, None)]


def test_a_run_from_before_the_later_look_is_judged_without_it(copy):
    """dozens-1 has neither file."""
    (copy / "plan.json").unlink()
    (copy / "later.jsonl").unlink()
    assert dozens_judge.report(copy)["verdict"] == "PASS"


def test_both_judges_say_the_same_of_each_machine(survived, replay):
    for case in "live", "panic":
        assert [replay(survived / f"{number}-{case}")[0] for number in (1, 2, 3)] == ["PASS"] * 3


def test_a_planted_loss_of_one_machine_is_found_and_named(tmp_path):
    def lose(rigs):
        rigs[1].reset = True
    root = played(tmp_path, planted=lose, **SURVIVES)
    said = dozens_judge.report(root)
    assert (said["verdict"], said["went_on"], said["not_on"]) == ("FAIL", 2, [2])
    assert not dozens_judge.expected(root, said) and "  not on: the machines of the rounds 2" in dozens_judge.lines(said)


def test_the_control_without_our_part_has_to_lose_all(tmp_path):
    root = played(tmp_path, new=True)
    said = dozens_judge.report(root)
    assert (said["verdict"], said["went_on"], said["not_on"]) == ("FAIL", 0, [1, 2, 3]) and dozens_judge.expected(root, said)
    assert not dozens_judge.expected(root, dict(said, went_on=1))


def test_no_crash_is_ordered_when_one_is_not_protected(tmp_path):
    def bare(rigs):
        rigs[2].waiting = "no room in the kept region"
    with pytest.raises(dozens.Told, match="1 of 3 machines are not protected"):
        played(tmp_path, planted=bare, **SURVIVES)
    root = tmp_path / "results/1-played"
    assert not list(root.glob("*-panic")) and dozens_judge.report(root)["verdict"] == "INCOMPLETE"


def test_a_try_without_a_crash_counts_for_nothing(tmp_path):
    root = played(tmp_path, crash=False, **SURVIVES)
    said = dozens_judge.report(root)
    assert (said["verdict"], said["reasons"]) == ("INCOMPLETE", ["no_crash"]) and dozens_judge.expected(root, said)


@pytest.mark.parametrize("row", [dict(error="TimeoutError"), dict(boot="another", word_ok=False), dict(word_ok=False), dict(boot="another")])
def test_a_machine_that_comes_back_and_stops_later_did_not_go_on(copy, row):
    lines = [json.loads(line) for line in (copy / "later.jsonl").read_text().splitlines()]
    lines[1] = dict(round=2, **row) if "error" in row else dict(lines[1], **row)
    (copy / "later.jsonl").write_text("".join(json.dumps(line) + "\n" for line in lines))
    said = dozens_judge.report(copy)
    assert (said["verdict"], said["went_on"], said["not_on"], said["stopped_later"]) == ("FAIL", 2, [2], [2])
    assert "  among these came back and stopped later: 2" in dozens_judge.lines(said)


def test_a_machine_that_stops_after_its_round_is_found(tmp_path):
    """Its round has ended well, and then it gives no answer any more, as one whose disk waits for room."""
    def stop(rigs):
        real, over = rigs[2].inspection, tmp_path / "results/1-played/3-panic/verdict.json"

        def inspection(timeout=2):
            if over.exists():
                raise TimeoutError("inspection")
            return real(timeout)
        rigs[2].inspection = inspection
    root = played(tmp_path, planted=stop, **SURVIVES)
    said = dozens_judge.report(root)
    assert (said["verdict"], said["not_on"], said["stopped_later"]) == ("FAIL", [3], [3])


def twice(root):
    """The files of the first machine once more, as those of the third."""
    shutil.rmtree(root / "3-panic")
    shutil.copytree(root / "1-panic", root / "3-panic")


def another_crash(root):
    rows = [json.loads(line) for line in (root / "2-panic/events.jsonl").read_text().splitlines()]
    for row in rows:
        if row["step"] == "panic":
            row["data"]["asked_ns"] += 1
    (root / "2-panic/events.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))


def another_plan(root):
    (root / "cases.json").write_text(json.dumps(json.loads((root / "cases.json").read_text())[:-1]))


@pytest.mark.parametrize("change,reason", [
    (twice, "a_machine_is_there_twice"), (another_crash, "not_one_crash"), (another_plan, "another_plan"),
    (lambda root: (root / "key-scan.json").unlink(), "not_searched_for_keys"),
    (lambda root: shutil.rmtree(root / "3-panic"), "unreadable"),
    (lambda root: (root / "3-panic/console-scan.log").unlink(), "witness_incomplete"),
    (lambda root: (root / "later.jsonl").unlink(), "unreadable"), (lambda root: (root / "later.jsonl").write_text(""), "not_asked_later"), (lambda root: shutil.rmtree(root / "2-live"), "not_well_before")])
def test_what_is_missing_or_wrong_is_no_pass(copy, change, reason):
    change(copy)
    said = dozens_judge.report(copy)
    assert said["verdict"] == "INCOMPLETE" and said["reasons"][0] == reason and not dozens_judge.expected(copy, said)


@contextmanager
def left(what):
    try:
        yield
    finally:
        raise RuntimeError(what)


@pytest.mark.parametrize("ends,error,only", [
    (["cleanup incomplete: machine", "cleanup incomplete: machine, disk"], None, True), (["cleanup incomplete: machine"], ValueError("a round"), False),
    (["cleanup incomplete: machine"], RuntimeError("the crash has no answer"), False), (["another", "cleanup incomplete: machine"], None, False)])
def test_what_is_left_on_a_server_hides_no_other_error(ends, error, only):
    with pytest.raises(RuntimeError) as raised, ExitStack() as stack:
        for end in ends:
            stack.enter_context(left(end))
        if error:
            raise error
    assert dozens.only_left_behind(raised.value) is only


def test_a_small_machine_is_asked_for(monkeypatch):
    asked = []
    monkeypatch.setattr(dozens.Rig, "make", lambda self, owner, kind, *args, command=(): asked.append((kind, args)))
    small = dozens.Small(1, 128)
    small.make(None, "machine", "create", "d", "--cpus", str(small.cpus), "--memory", "512M", "--net", "512M")
    assert asked == [("machine", ("create", "d", "--cpus", "1", "--memory", "128M", "--net", "512M"))]


RECORDED = Path(__file__).resolve().parents[2] / "results/dozens"


@pytest.fixture(scope="module", params=sorted(path.name.removesuffix(".tar.xz") for path in RECORDED.glob("*.tar.xz")))
def recorded(request, tmp_path_factory):
    to = tmp_path_factory.mktemp("recorded")
    with tarfile.open(RECORDED / f"{request.param}.tar.xz") as packed:
        packed.extractall(to, filter="data")
    return to / request.param


def test_the_recorded_machines_are_counted_again():
    assert "\n".join(dozens_judge.count(RECORDED)) + "\n" == (RECORDED / "count.txt").read_text(encoding="utf-8")


def test_both_judges_say_the_same_of_each_recorded_machine(recorded, replay):
    said = dozens_judge.report(recorded)
    # The pause that count.txt gives is the silence that the judge measured, wherever a machine went on.
    pauses = {str(number): pause for number, pause, _ in dozens_judge.each(recorded, said)}
    assert {number: pauses[number] for number in said["silent_ms"]} == said["silent_ms"]
    for trial in json.loads((recorded / "cases.json").read_text()):
        verdict = replay(recorded / f"{trial['round']}-{trial['case']}")[0]
        lost = trial["case"] == "panic" and trial["round"] in {*said["not_on"]} - {*said["stopped_later"]}
        assert verdict == ("FAIL" if lost else "PASS")


def test_the_page_says_what_was_counted():
    """Its numbers are those of count.txt, which is made again above: how many went on, the pauses, and the memory of dozens-2."""
    page, text = ((RECORDED / name).read_text(encoding="utf-8") for name in ("README.md", "count.txt"))
    facts = {fact.pop("id"): fact for fact in (json.loads(line[5:]) for line in text.splitlines() if line.startswith("FACT "))}
    rows = {name: row for row in page.splitlines() for name in re.findall(r"^\| \[`(dozens-[\w-]+)`\]", row)}
    assert set(rows) == {name.removesuffix("-went-on") for name in facts if name.endswith("-went-on")}
    for name, row in rows.items():
        went_on, pause = facts[f"{name}-went-on"], facts.get(f"{name}-pause-ms")
        assert f"| {went_on['value']} of {went_on['n']} <!--" in row
        if pause:
            assert f"| {facts[f'{name}-shortest-pause-ms']['value']:,}, {pause['value']:,} and {pause['worst']:,} ms <!--" in row
    shortest, longest, stopped = facts["dozens-2-shortest-pause-ms"]["value"], facts["dozens-2-pause-ms"]["worst"], facts["dozens-1-stopped-later"]
    assert f"Each was silent for {shortest:,} to {longest:,} ms." in page
    assert f"In the first round {stopped['value']} of {stopped['n']} stopped again" in page
    memory = re.findall(r"^memory, \w+: (.*) available, (.*) of the kept region in use, QEMU has (.*)$", text.split("== dozens-2:")[1].split("== ")[0], re.M)
    assert len(memory) == 4 and re.findall(r"^\| [^|]+ \| ([\d,]+ of [\d,]+ MiB) \| ([\d,]+ of [\d,]+ MiB) \| ([\d,]+ MiB) \|$", page, re.M) == memory
    pool = re.findall(r"^new places in the pool after the crash: (\d+) of (\d+) MiB each, for (\d+) of (\d+) disks with (\d+) to (\d+) for each, within ([\d.]+) s", text, re.M)
    short, room = pool
    assert short[:6] == ("30", "64", "19", "32", "1", "3") and f"64 MiB each, and within {short[6]} s the worker gave out {short[0]}." in page
    assert f"  {stopped['value']} disks were given none, and they are those of the {stopped['value']} machines that stopped later\n" in text
    assert room[1:6] == ("64", "32", "32", "5", "5") and facts["dozens-2-room-mib"] == dict(facts["dozens-2-room-mib"], value=5 * 64, worst=5 * 64, n=32)
    assert f"each disk took {facts['dozens-2-room-mib']['value']} MiB of new places after the crash, five places of 64 MiB" in page
    # tests/claims.py passes over a line of a text that has a mark "not a result", and this line of the limits has one. So its two
    # sentences are held here against the lines of the run.
    limits = (RECORDED.parents[1] / "docs/LIMITS.md").read_text(encoding="utf-8")
    assert f"each disk took {facts['dozens-2-room-mib']['value']} MiB of new places after the crash." in limits
    assert f"The disks had been given {short[0]} new places of {short[1]} MiB within {short[6]} s, and then no more." in limits
