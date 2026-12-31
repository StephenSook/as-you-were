"""The bars stand in one file. Both judges read them there, and the page shows them."""
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

import bars
from conftest import apart, change
from faults import catalog, schedule
import judge
from record import rows
import run
from test_accept import CASES

HERE = Path(__file__).resolve().parent
SOURCE = {name: (HERE / name).read_text() for name in ("judge.py", "witness.py", "recheck.go")}


def test_the_bars_are_these():
    """Whoever moves one has to move it here too, in the open."""
    assert {name: bar["value"] for name, bar in bars.BARS["limits"].items()} == dict(
        recovery_ms=120_000, rest_ms=500, timer_ms=10, connections=2)
    assert [(p["case"], p.get("takeover", False), p["expected"], p["reason"], p.get("one_of"), p.get("none_of"))
            for p in bars.BARS["planted"]] == [
        ("live", False, "PASS", "no_crash_continuous", None, None),
        ("restart", False, "FAIL", "guest_restarted", ["connection_reset", "connection_closed"], ["disk_lost_writes"]),
        ("panic", False, "FAIL", "guest_restarted", ["connection_reset", "connection_closed"], None),
        ("panic", True, "PASS", "crash_survived", None, None),
        ("change", True, "PASS", "change_survived", None, None),
        ("stopped", False, "FAIL", "guest_silent", None, None),
        ("cut", False, "FAIL", "connection_silent", None, None)]
    assert [p["point"] for p in bars.BARS["points"]] == list(range(1, 11))


def test_a_changed_bar_is_seen(tmp_path):
    for name in ("bars.json", "cases.json", "plan.sha256"):
        shutil.copy(HERE / name, tmp_path)
    assert bars.whole("bars.json", tmp_path) == (HERE / "bars.json").read_bytes()
    text = (tmp_path / "bars.json").read_text()
    (tmp_path / "bars.json").write_text(text.replace("120000", "240000"))
    with pytest.raises(ValueError, match="bars.json"):
        bars.whole("bars.json", tmp_path)


def silent(raw, waited):
    asked = rows(raw / "caller.jsonl")[-1]["t_ms"]
    change(raw, "guest.jsonl", lambda lines: lines.pop())

    def stop(lines):
        for e in lines[2:]:
            e["t_ms"] = asked + waited
        lines[2]["data"].update(result="missing_reply", waited_ms=waited)
    change(raw, "events.jsonl", stop)


@pytest.mark.parametrize("name,value,case,before,after", [
    ("recovery_ms", 110_000, "silent", ("INCOMPLETE", "missing_reply"), ("FAIL", "guest_silent")),
    ("rest_ms", 100_000, "panic", ("PASS", "crash_survived"), ("INCOMPLETE", "no_request_met_the_crash")),
    ("timer_ms", 1_000_000, "live", ("PASS", "no_crash_continuous"), ("FAIL", "timer_stalled")),
    ("connections", 3, "live", ("PASS", "no_crash_continuous"), ("INCOMPLETE", "missing_stream"))])
def test_both_judges_read_each_limit(played, recovered, tmp_path, name, value, case, before, after):
    """One that stood in the program too would not move with the file."""
    raw = apart(recovered / "1-panic" if case == "panic" else played / "1-live", tmp_path)
    if case == "silent":
        silent(raw, 115_000)
    tree = tmp_path / "tree"
    for part in ("rounds", "qemu"):
        shutil.copytree(HERE.parent / part, tree / "tests" / part, ignore=shutil.ignore_patterns("__pycache__"))
    here = tree / "tests/rounds"

    def ask():
        code = "import record, sys; from pathlib import Path\n" \
               "print(record.json.dumps(record.ask(Path(sys.argv[1]), record.build(Path(sys.argv[2])))))"
        out = subprocess.run([sys.executable, "-B", "-c", code, raw, tmp_path / "checker"], cwd=here,
                             check=True, capture_output=True, text=True).stdout
        return [(a["verdict"], a["reasons"][0]) for a in json.loads(out)]
    assert ask() == [before] * 2
    said = json.loads((here / "bars.json").read_text())
    said["limits"][name]["value"] = value
    (here / "bars.json").write_text(json.dumps(said))
    lines = [f"{sha256((here / n).read_bytes()).hexdigest()}  {n}\n" for n in ("bars.json", "cases.json")]
    (here / "plan.sha256").write_text("".join(lines))
    assert ask() == [after] * 2


def test_no_second_judge_without_its_bars(tmp_path):
    """A limit that is not there must not be nought."""
    shutil.copy(HERE / "recheck.go", tmp_path)
    said = json.loads((HERE / "bars.json").read_text())
    del said["limits"]["timer_ms"]
    (tmp_path / "bars.json").write_text(json.dumps(said))
    subprocess.run(["go", "build", "-o", tmp_path / "checker", tmp_path / "recheck.go"], check=True, timeout=90)
    asked = subprocess.run([tmp_path / "checker", tmp_path], capture_output=True, text=True)
    assert asked.returncode and "timer_ms" in asked.stderr and not asked.stdout


def test_each_point_has_the_checks_and_names_that_the_judges_have():
    points = [*bars.BARS["points"], bars.BARS["files"]]
    checks = [name for p in points for name in p["checks"]]
    assert sorted(checks) == sorted(c.__name__ for c in judge.CHECKS)
    said = {v: {n for p in points for n in p.get(v, [])} for v in ("FAIL", "INCOMPLETE", "INVALID")}
    python, go = SOURCE["judge.py"] + SOURCE["witness.py"], SOURCE["recheck.go"]
    assert set(re.findall(r'Violation\("([a-z_]+)"\)', python)) <= said["FAIL"]
    assert set(re.findall(r'(?:violate\(.*|violation\()"([a-z_]*[a-z])"\)', go)) <= said["FAIL"]
    own = {"missing_" + name for name in checks}
    assert set(re.findall(r'Missing\("([a-z_]+)"\)', python)) <= said["INCOMPLETE"] | own
    assert set(re.findall(r'(?:need\(.*|gap\()"([a-z_]+)"\)', go)) <= said["INCOMPLETE"] | own
    for name in set().union(*said.values()) - own:
        assert f'"{name}"' in python, name


@pytest.mark.parametrize("what", CASES)
def test_each_lie_is_caught_at_its_point(what):
    point, check, _, verdict, name = CASES[what]
    bar = bars.BARS["points"][point - 1] if point else bars.BARS["files"]
    assert bar.get("point", 0) == point and (name in bar[verdict] or (verdict, name) == ("INCOMPLETE", "missing_" + check))
    assert check in bar["checks"] or point == 10 and not bar["checks"]


def test_what_is_only_measured_moves_no_verdict(recovered, monkeypatch):
    raw = recovered / "1-panic"
    measured = bars.BARS["measured"]
    assert measured.keys() == {*judge.SAID, "worker_restarted_ms"} - {"reasons", "rig"}
    huge = 10**9

    class Slow(judge.Round):
        def __init__(self, path):
            super().__init__(path)
            self.waited = self.silence = self.resent = self.newcomer = huge
            self.next = (huge, huge, "request")
    monkeypatch.setattr(judge, "Round", Slow)
    said = judge.report(raw)
    assert (said["verdict"], said["reasons"]) == ("PASS", ["crash_survived"])
    assert {k for k, v in said.items() if v == huge} == {
        "waited_ms", "silence_ms", "resent", "next_wait_ms", "next_wait_at_ms", "new_connection_ms"}


def test_the_planted_faults_are_those_of_the_rounds():
    cases = catalog()
    names = {(p["case"], p.get("takeover", False)) for p in bars.BARS["planted"]}
    assert {case for case, _ in names} == {*cases["cases"], *cases["silent"], *cases["ordered"], *cases["refused"]}
    for suite in run.SUITES:
        for takeover in (False, True):
            for trial in schedule(cases, [7], takeover, suite):
                bar = bars.planted(trial["case"], takeover)
                assert (trial["expected"], trial["reason"]) == (bar["expected"], bar["reason"])


def test_a_fault_is_caught_only_with_what_belongs_to_it(played, monkeypatch):
    raw = played / "1-panic"
    trial = rows(raw / "meta.json")[0]["trial"]
    assert run.observed(raw, trial)
    bar = dict(bars.planted("panic", False), one_of=["console_stalled"])
    monkeypatch.setattr(run, "planted", lambda *_: bar)
    assert not run.observed(raw, trial)


def test_the_page_shows_the_bars(tmp_path):
    page = tmp_path / "README.md"
    shutil.copy(HERE / "README.md", page)
    bars.readme(True, page)
    page.write_text(page.read_text().replace("120,000", "240,000"))
    with pytest.raises(SystemExit, match="bars.py"):
        bars.readme(True, page)
    bars.readme(False, page)
    assert page.read_bytes() == (HERE / "README.md").read_bytes()
