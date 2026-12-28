"""Check a real transcript, then damage it and sign the changed bytes again."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys

import pytest

import cluster_judge
from conftest import apart, change, recount
from judge import VIRTAX, judge, report
import record
import run
import stock_judge
import test_below
import test_cluster_sum
import test_died_sum
import test_elsewhere_sum
import test_started_sum
from virtax import TODAY
from witness import save

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "results/witness-checks"
COUNTER = ROOT / "tests/hundred/count.py"
THE_DAY, LEFT_OUT = ROOT / "results/again/beacon/day", "nobody here: its raw files are left out"


def test_tamper(played, tmp_path, checker):
    run = tmp_path / "run-live"
    record.pack(played / "1-live", run, checker)
    assert record.check(run, checker) == ("PASS", "PASS")
    log = run / "guest.jsonl"
    lines = log.read_bytes().splitlines(keepends=True)
    row = json.loads(lines[-1])
    row["chain"] = "0" * 64
    log.write_bytes(b"".join(lines[:-1]) + json.dumps(row).encode() + b"\n")
    with pytest.raises(ValueError, match="checksum"):
        record.check(run, checker)
    record.seal(run)
    assert record.check(run, checker) == ("FAIL", "FAIL")
    log.write_bytes(b"".join(lines[:-1]))
    record.seal(run)
    assert record.check(run, checker) == ("INCOMPLETE", "INCOMPLETE")


def test_a_folder_that_is_not_packed(played, checker):
    """No checksums at all is no sign of a change."""
    assert record.go(checker, played / "1-live")["reasons"] == ["not_packed"]


@pytest.mark.parametrize("packed", [False, True])
def test_both_judges_for_a_stranger(played, tmp_path, checker, packed):
    """One command for one folder, as it was recorded or packed."""
    folder = played / "1-panic"
    if packed:
        record.pack(folder, tmp_path / "run-panic", checker)
        folder = tmp_path / "run-panic"
    before = sorted(p.name for p in folder.iterdir())
    said = subprocess.run([sys.executable, record.__file__, folder], capture_output=True, text=True, timeout=120)
    python, other = map(json.loads, said.stdout.splitlines())
    assert (python.pop("judge"), other.pop("judge")) == ("judge.py", "recheck.go")
    assert python == other == report(played / "1-panic")
    assert said.returncode == 0 and sorted(p.name for p in folder.iterdir()) == before


@pytest.mark.parametrize("fault,answer", [
    ("no timer", "INCOMPLETE"), ("early", "FAIL"), ("old", "FAIL"), ("exact", "PASS")])
def test_timer_of_one_processor(played, tmp_path, checker, fault, answer):
    """Processor 0 is well each time. Both replays have to look at the other one."""
    raw = apart(played / "1-live", tmp_path)
    lines = [json.loads(s) for s in (raw / "guest.jsonl").read_text().splitlines()]
    before, timers = lines[0]["devices"]["timers"], lines[-2]["devices"]["timers"]
    start, fired = timers["1"]
    if fault == "no timer":
        del timers["1"]
    else:
        timers["1"] = {"early": [start, start + 9_999_999], "exact": [start, start + 10_000_000],
                       "old": [before["1"][1], fired]}[fault]
    (raw / "guest.jsonl").write_bytes(b"".join(map(record.line, lines)))
    recount(raw)
    assert record.pack(raw, tmp_path / "run-timer", checker) == answer


def test_negative(played, tmp_path, checker):
    run = tmp_path / "run-plain"
    record.pack(played / "2-panic", run, checker)
    assert record.check(run, checker) == ("FAIL", "FAIL")
    rows = (run / "count.csv").read_text().splitlines()
    assert rows[0] == "t_ms,count" and rows[-1].endswith(",")
    events = [json.loads(row) for row in (run / "events.jsonl").read_text().splitlines()]
    assert events[0]["step"] == "panic"
    for e in events:
        assert e["text"] in (run / e["file"]).read_text().splitlines()[e["line"] - 1]


def test_old_facts_survive_missing_input(tmp_path, checker):
    root = tmp_path / "results"
    shutil.copytree(RAW, root / RAW.name)
    record.facts(root, checker)
    output = root / "facts.json"
    old = output.read_bytes()
    plain = json.loads(old)["control-plain"]
    assert plain["must_fail"] and plain["value"] == 0 and plain["n"] == 3
    # Of the writes only those that were confirmed when the panic was seen.
    kept = json.loads(old)["control-plain-confirmed-before-on-disk"]
    assert (kept["value"], kept["n"], kept["unit"]) == (0, 68 + 18 + 31, "writes") and kept["virtax"] == plain["virtax"]
    # What the crashes met is counted apart: a request of ours, or only a line of the guest.
    assert {case: found["met_by"] for case, found in plain["cases"].items()} == {
        "live": {}, "restart": {}, "panic": {"guest_line": 1, "request": 2}}
    record.facts(root, checker, verify=True)
    # The run that the fact names is there, and it is made from the same files.
    named = root / plain["run"]
    assert record.check(named, checker) == ("FAIL", "FAIL")
    shutil.move(named, tmp_path / "away")
    with pytest.raises(ValueError, match="run-plain"):
        record.facts(root, checker, verify=True)
    shutil.move(tmp_path / "away", named)
    (root / RAW.name / "1-panic/guest.jsonl").unlink()
    with pytest.raises((ValueError, OSError)):
        record.facts(root, checker)
    assert old == output.read_bytes()


def test_a_round_with_help_does_not_count(tmp_path, checker):
    """The line of the round says that it counts. Its own files say that a hand helped."""
    root = tmp_path / "results"
    shutil.copytree(RAW, root / RAW.name)
    record.facts(root, checker)
    change(root / RAW.name / "2-panic", "meta.json", lambda rows: rows[0].update(by_hand=["started the guest"]))
    with pytest.raises(ValueError, match="2-panic"):
        record.facts(root, checker)


def test_saved_control(tmp_path, checker):
    run = tmp_path / "run-plain"
    record.pack(RAW / "1-panic", run, checker)
    sample = ROOT / "results/run-plain"
    assert record.check(sample, checker) == ("FAIL", "FAIL")
    assert record.sums(run) == record.sums(sample)


def test_counts():
    rows = [{"t_ms": n, "count": i+1} for i, n in enumerate([0, 99, 100, 300, 311])]
    assert record.samples(rows, 311) == [(0, 2), (100, 3), (200, None), (300, 4)]


@pytest.mark.parametrize("waited,back,answer", [
    (119_999, True, "INCOMPLETE"), (120_000, True, "FAIL"), (120_000, False, "INCOMPLETE")])
def test_silence_after_the_comeback(tmp_path, silence, checker, waited, back, answer):
    """Both replays work the failure out from the times. The recorded verdict does not count."""
    raw = apart(silence, tmp_path)
    asked = json.loads((raw / "caller.jsonl").read_text().splitlines()[-1])["t_ms"]
    events = [json.loads(s) for s in (raw / "events.jsonl").read_text().splitlines()]
    boots = next(e["data"] for e in events if e["step"] == "kernel_changed")
    if not back:
        boots["after"] = boots["before"]
    for e in events[[e["step"] for e in events].index("stream"):]:
        e["t_ms"] = asked + waited
        if e["step"] == "stream":
            e["data"]["waited_ms"] = waited
    (raw / "events.jsonl").write_bytes(b"".join(map(record.line, events)))
    assert record.pack(raw, tmp_path / "run-silent", checker) == answer
    assert record.check(tmp_path / "run-silent", checker) == (answer, answer)


def test_a_caller_that_stopped_listening(tmp_path, silence, checker):
    """Late in the record is not the same as waited for."""
    raw = apart(silence, tmp_path)
    events = [json.loads(s) for s in (raw / "events.jsonl").read_text().splitlines()]
    for e in events[[e["step"] for e in events].index("stream"):]:
        e["t_ms"] += 200_000
    (raw / "events.jsonl").write_bytes(b"".join(map(record.line, events)))
    assert record.pack(raw, tmp_path / "run-idle", checker) == "INCOMPLETE"


def of_three_servers(folder):
    """A run of three.sh. Its verdict is about all of its rounds together, and cluster_judge.py gives it."""
    return (folder / "servers.jsonl").exists()


def differs(run):
    """Where the present judge says something else of this run than its verdict.json. More than that says nothing against
    it: a later judge can look at more."""
    def within(said, found, at):
        if isinstance(said, dict) and isinstance(found, dict):
            return [name for key in said for name in within(said[key], found.get(key, "nothing"), [*at, key])]
        return [] if said == found else ["/".join(at)]
    now = json.loads(json.dumps(cluster_judge.judge(run)))
    return within(json.loads((run / "verdict.json").read_text()), now, [run.name])


@pytest.mark.parametrize("name,at,where", [
    ("verdict.json", b'"kept":', "1/kept"), ("verdict.json", b'"confirmed":', "1/machines/1/confirmed"),
    ("3-panic/guest.jsonl", b'"chain":"', "1/verdict"), ("crash.jsonl", b'"asked_ns": "', "1/verdict")])
def test_one_other_byte_in_a_run_of_three_servers_is_seen(tmp_path, name, at, where):
    run = shutil.copytree(ROOT / "results/cluster-ours/1", tmp_path / "1")
    assert of_three_servers(run) and not differs(run)
    data = bytearray((run / name).read_bytes())
    place = data.index(at) + len(at)
    data[place] = ord("7" if data[place] != ord("7") else "6")
    (run / name).write_bytes(data)
    assert where in differs(run)


def of_a_run(run):
    """The folders of the rounds of a run and who judges them. Each row says what that judge says today."""
    judged = {}
    for row in record.rows(run / "rounds.jsonl"):
        folders = stock_judge.places(run, row["case"]) if row["case"] in stock_judge.CASES else ()
        if "round" in row:
            who, folders = "judge.py", [run / f"{row['round']}-{row['case']}"]
            found = report(folders[0])
            assert row["verdict"] == found["verdict"] and record.fits(row, found) and row["hits"] == 1, folders[0]
        elif folders and folders[0].is_dir():  # Of stock.py: what the clients were told, and the round of the witness.
            who, found = "stock_judge.py", stock_judge.report(run, row["case"])
            assert found == {k: row[k] for k in found} and record.rows(folders[0] / "verdict.json") == [found], folders[0]
        else:
            raise ValueError(f"{run}: no judge knows the row {row}")
        judged |= dict.fromkeys(folders, who)
    return judged


def of_the_day(run):
    """The one row whose raw files are too large for the repository, so that nobody can count it again here. It names each file that the
    counter needs by its hash, but for the machine's own one, which could not be fetched. Its page tells the loss, and says what is missing."""
    needs = {"asks.txt", "asks.pcap", "listens.txt", "listens.pcap", "console-A.txt"}
    named = re.findall(r"^[0-9a-f]{64} +\d+  (\S+)$", (run / "LEFT-OUT.txt").read_text(encoding="utf-8"), re.M)
    own, second, stopped, left, page = ((run / name).read_text(encoding="utf-8") for name in ("own-count.txt", "second-count.txt", "stopped.txt", "left.txt", "README.md"))
    assert needs <= set(named) and not [name for name in {*named, "numbers.txt", "numbers.txt.gz"} if (run / name).exists() or (run / f"{name}.xz").exists()]
    assert left.startswith("the machine's file was not read: ") and second == "NOT COUNTED: FileNotFoundError: numbers.txt\n"
    assert re.findall(r"^(asks|listens): HELD: [\d,]+ lines .* none missing, none twice", own, re.M) == ["asks", "listens"]
    top = " ".join(page.split("## How it ended")[0].split())
    assert "**This row was lost.**" in top and "The fault came at crash 1,083." in top and " ".join(stopped.split()) in top
    assert "the loop's own says HELD, the second says NOT COUNTED: FileNotFoundError: numbers.txt" in top
    assert "Without them a reader cannot repeat the counts." in page
    return LEFT_OUT


def of_a_loop(run):
    """Crashes one after the other have no case and no judge of a single round. Their counter says the same again."""
    if run == THE_DAY:
        return of_the_day(run)
    again = subprocess.run([sys.executable, "-I", str(COUNTER), str(run)], capture_output=True, text=True)
    assert again.stdout and again.stdout == (run / "second-count.txt").read_text(encoding="utf-8"), run
    return COUNTER.name


def of_all(results, checker):
    """Each folder with rows or a verdict that is not set aside, and who says the same of it today. One that no judge takes
    is an error."""
    def having(name):
        return [p.parent for p in sorted(results.rglob(name)) if "superseded" not in p.relative_to(results).parts]
    judged = {}
    for run in having("rounds.jsonl"):
        judged |= {run: of_a_loop(run)} if (run / "second-count.txt").exists() else of_a_run(run)
    for p in having("verdict.json"):
        said = json.loads((p / "verdict.json").read_text())
        if p.name.startswith("run-"):
            assert record.check(p, checker) == (said["python"], said["go"]), p
            judged[p] = "both judges"
        elif of_three_servers(p):
            assert not differs(p), p
            judged[p] = "cluster_judge.py"
        elif p not in judged:
            raise ValueError(f"{p}: no judge knows this verdict")
        elif (p / "caller.jsonl").exists():  # This is what the caller said by itself.
            assert said["verdict"] != "PASS" or judge(p) == "PASS", p
    return judged


def test_no_other_row_may_leave_out_its_raw_files(tmp_path):
    """A copy of the day in another folder is not the day, and neither is a counted row that lost a raw file."""
    copy = shutil.copytree(THE_DAY, tmp_path / "day")
    ten = shutil.copytree(ROOT / "results/again/beacon/ten", tmp_path / "ten")
    assert of_a_loop(ten) == COUNTER.name
    (ten / "asks.txt.xz").unlink()
    shutil.copyfile(THE_DAY / "LEFT-OUT.txt", ten / "LEFT-OUT.txt")
    for run in (copy, ten):
        with pytest.raises(AssertionError):
            of_a_loop(run)


def test_every_counted_verdict_is_ours(checker, tmp_path):
    """A folder of results says only what the present judge says too, or it is set aside."""
    results = ROOT / "results"
    judged = of_all(results, checker)
    assert set(judged.values()) == {
        "judge.py", "stock_judge.py", "cluster_judge.py", "both judges", "count.py", LEFT_OUT}
    assert [run for run, who in judged.items() if who == LEFT_OUT] == [THE_DAY]
    stock = stock_judge.unpacked(results / "stock", tmp_path)
    assert len(stock) > 5 and all(len(of_a_run(run)) == 4 for run in stock.values())


def test_every_archive_is_of_a_series_that_is_judged_again():
    """What lies in an archive is not seen above. Each of these has a test or a program that unpacks it and asks its
    judge."""
    results = ROOT / "results"
    packed = {p.parent for p in results.rglob("*.tar*") if "superseded" not in p.relative_to(results).parts}
    known = {*test_cluster_sum.RECORDED, *(test_died_sum.RECORDED / name for name in test_died_sum.SERIES),
             *(test_elsewhere_sum.RECORDED / name for name in test_elsewhere_sum.SERIES),
             test_below.RECORDED / "after-a-crash", test_started_sum.RECORDED, results / "stock"}
    assert packed and not packed - known


@pytest.fixture
def few(tmp_path):
    """Some results: a run of stock.py and one of run.py."""
    for name in ("stock/1-ours", "net/busy-1/results/round"):
        shutil.copytree(ROOT / "results" / name, tmp_path / "results" / name)
    return tmp_path / "results"


def rows(folder, mutate):
    return lambda results: change(results / folder, "rounds.jsonl", mutate)


def new(name, text):
    def write(results):
        (results / "new").mkdir()
        (results / "new" / name).write_text(json.dumps(text) + "\n")
    return write


STOCK, WITNESS = "stock/1-ours", "net/busy-1/results/round"
UNKNOWN = {
    "a round of stock.py without its clients": lambda results: shutil.rmtree(results / STOCK / "1-panic-clients"),
    "a row that names no round": rows(WITNESS, lambda rows: rows[0].pop("round")),
    "a row of another case": rows(STOCK, lambda rows: rows[0].update(case="off")),
    "a round without its row": rows(STOCK, lambda rows: rows.pop()),
    "a round of run.py without its row": rows(WITNESS, lambda rows: rows.pop()),
    "rows without any verdict beside them": new("rounds.jsonl", dict(case="off", verdict="PASS")),
    "a verdict without a row": new("verdict.json", dict(verdict="FAIL"))}
OTHERS = {
    "another verdict in the row": rows(STOCK, lambda rows: rows[0].update(verdict="FAIL")),
    "another reason in the row": rows(STOCK, lambda rows: rows[0].update(reasons=["no_crash"])),
    "a shorter wait in the row": rows(STOCK, lambda rows: rows[0]["waited_ms"].update(psql=1)),
    "a shorter wait in the verdict": lambda results: change(
        results / STOCK / "1-panic-clients", "verdict.json", lambda rows: rows[0]["waited_ms"].update(psql=1)),
    "a session that the clients did not see": lambda results: change(
        results / STOCK / "1-panic-clients", "clients.jsonl", lambda rows: rows.pop())}


def test_the_few_are_judged(few, checker):
    assert set(of_all(few, checker).values()) == {"judge.py", "stock_judge.py"}


@pytest.mark.parametrize("what", UNKNOWN)
def test_a_folder_that_no_judge_takes_is_an_error(few, checker, what):
    UNKNOWN[what](few)
    with pytest.raises(ValueError, match="no judge knows"):
        of_all(few, checker)


@pytest.mark.parametrize("what", OTHERS)
def test_a_round_of_stock_that_says_something_else_is_seen(few, checker, what):
    OTHERS[what](few)
    with pytest.raises(AssertionError, match="1-panic-clients"):
        of_all(few, checker)


def test_the_plan_is_the_one_from_before_the_run(tmp_path, played, checker):
    """It was written before the first round. The second judge holds the round against that, and not against its own word."""
    run = shutil.copytree(played, tmp_path / "run")
    plan = json.loads((run / "cases.json").read_text())
    assert len(plan) == 6 and record.pack(run / "1-live", tmp_path / "run-whole", checker) == "PASS"
    assert json.loads((tmp_path / "run-whole/cases.json").read_text()) == plan
    for n, other in enumerate(([dict(plan[0], seed=plan[0]["seed"] + 2), *plan[1:]], plan[1:], [plan[0], *plan])):
        (run / "cases.json").write_text(json.dumps(other))
        with pytest.raises(ValueError, match="disagreement .*missing_trial"):
            record.pack(run / "1-live", tmp_path / f"run-{n}", checker)
    (run / "cases.json").unlink()
    with pytest.raises(ValueError, match="cases.json"):
        record.pack(run / "1-live", tmp_path / "run-alone", checker)


def test_two_versions_of_virtax_are_not_one_number(tmp_path, played, checker):
    """All rounds of one fact ran on the same virtax, and the fact says on which."""
    root = tmp_path / "results"
    checks = shutil.copytree(played, root / "witness-checks")
    plain = record.controls(root, checker)["control-plain"]
    assert plain["virtax"] == TODAY and plain["rig"] == "qemu"
    other = next(name for name in VIRTAX if name != TODAY)
    change(checks / "2-live", "meta.json", lambda rows: rows[0].update(
        virtax=f"vx {other}, built from {VIRTAX[other]}."))
    with pytest.raises(ValueError, match="one virtax"):
        record.controls(root, checker)


@pytest.fixture
def earlier(tmp_path, played):
    """A repository in which the judges of the round's commit wanted form 4, and a round of that commit."""
    repo = tmp_path / "repository"
    for name in ("rounds", "qemu"):
        shutil.copytree(ROOT / "tests" / name, repo / "tests" / name, ignore=shutil.ignore_patterns("__pycache__"))
    for name, now, then in (("judge.py", "OLDEST, SCHEMA = 5, 6\n", "OLDEST, SCHEMA = 4, 4\n"),
                            ("recheck.go", "const oldest, form = 5, 6\n", "const oldest, form = 4, 4\n")):
        file = repo / "tests/rounds" / name
        text = file.read_text()
        assert text.count(now) == 1
        file.write_text(text.replace(now, then))

    def git(*args):
        return subprocess.run(["git", "-C", repo, "-c", "user.name=t", "-c", "user.email=t@localhost", *args],
                              check=True, capture_output=True, text=True).stdout.strip()
    git("init", "-q")
    git("add", ".")
    git("commit", "-q", "-m", "judges of form 4")
    raw = shutil.copytree(played / "1-live", tmp_path / "raw")
    change(raw, "meta.json", lambda rows: (rows[0].update(schema=4), rows[0]["provenance"].update(
        commit=git("rev-parse", "HEAD"), source_sha256=run.sources(repo / "tests/rounds"))))
    return repo, raw, git


def test_the_judges_of_its_time(earlier, tmp_path, checker):
    """A round of an older form can be asked about with the judges that knew it."""
    repo, raw, _ = earlier
    assert [a["reasons"] for a in record.ask(raw, checker)] == [["recorded_before_form_5"]] * 2
    record.pack(raw, tmp_path / "run-old", checker)
    for folder in (raw, tmp_path / "run-old"):
        before = {p.name: p.read_bytes() for p in folder.iterdir()}
        commit, answers = record.then(folder, repo)
        assert len(commit) == 40 and [a["reasons"] for a in answers] == [["no_crash_continuous"]] * 2
        assert before == {p.name: p.read_bytes() for p in folder.iterdir()}


def test_judges_that_were_changed_since(earlier):
    """The round names the hash of each program that ran. Another one is not the judge of its time."""
    repo, raw, _ = earlier
    assert {"judge.py", "recheck.go", "bars.json", "cases.json", "plan.sha256", "guest.sh"} <= run.sources().keys()
    change(raw, "meta.json", lambda rows: rows[0]["provenance"]["source_sha256"].update({"recheck.go": "0" * 64}))
    with pytest.raises(ValueError, match="recheck.go"):
        record.then(raw, repo)
    change(raw, "meta.json", lambda rows: rows[0]["provenance"].update(commit="0" * 40))
    with pytest.raises(ValueError, match="history"):
        record.then(raw, repo)


def test_no_program_of_a_stranger_runs(earlier, tmp_path):
    """The round itself names the commit and the hashes. Whoever sends a round could name a commit of their
    own, which lies in the store of a repository as soon as somebody has fetched a pull request."""
    repo, raw, git = earlier
    ours, ran = git("rev-parse", "HEAD"), tmp_path / "ran"
    git("checkout", "-q", "-b", "stranger")
    with (repo / "tests/rounds/record.py").open("a") as f:
        f.write(f"\nPath({str(ran)!r}).touch()\n")
    git("commit", "-q", "-a", "-m", "not ours")
    change(raw, "meta.json", lambda rows: rows[0]["provenance"].update(
        commit=git("rev-parse", "HEAD"), source_sha256=run.sources(repo / "tests/rounds")))
    git("checkout", "-q", ours)
    with pytest.raises(ValueError, match="not in the history"):
        record.then(raw, repo)
    assert not ran.exists()
    # Taken in, it is one of ours. A clone in which another branch is checked out has it in origin/main.
    git("update-ref", "refs/remotes/origin/main", "stranger")
    assert len(record.then(raw, repo)[1]) == 2 and ran.exists()


@pytest.mark.parametrize("named", [{}, None, "judge.py", "recheck.go", "witness.py", "cases.json", "bars.json"])
def test_every_program_has_to_be_named(earlier, named):
    """The hashes say which programs the round used. One that is not among them is not asked."""
    repo, raw, _ = earlier

    def lose(rows):
        if isinstance(named, str):
            del rows[0]["provenance"]["source_sha256"][named]
        else:
            rows[0]["provenance"]["source_sha256"] = named
    change(raw, "meta.json", lose)
    with pytest.raises(ValueError, match=named if isinstance(named, str) else "names no"):
        record.then(raw, repo)


def test_facts_leave_out_what_is_set_aside(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(ROOT / "tests")
    monkeypatch.chdir(tmp_path)
    from facts import read
    fact = 'FACT {"id":"%s","value":1,"unit":"s","n":1,"worst":1,"commit":"c","run":"r"}\n'
    for name in ("counted", "superseded/old", "early"):
        (tmp_path / "results" / name).mkdir(parents=True)
        (tmp_path / "results" / name / "log.txt").write_text(fact % name)
    found = read()
    assert list(found) == ["counted"]
    # A sample above the line that changes later is seen by the hash of the file.
    (tmp_path / "results/counted/log.txt").write_text("sample 2\n" + fact % "counted")
    assert read()["counted"]["source_sha256"] != found["counted"]["source_sha256"]
