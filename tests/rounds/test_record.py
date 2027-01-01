"""Check a real transcript, then damage it and sign the changed bytes again."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
from unittest.mock import patch

import pytest

import cluster_judge
from conftest import apart, change, recount
import disks_judge
from judge import VIRTAX, judge, report
import record
import run
import stock_judge
import test_away_crash_sum
import test_away_sum
import test_below
import test_broken_pages
import test_change_page
import test_cluster_sum
import test_died_sum
import test_dozens
import test_elsewhere_sum
import test_hardware_refusal
import test_images
import test_kernels
import test_late_stop
import test_machine_check
import test_missed_freeze
import test_moments
import test_move_crash
import test_node_line
import test_nudge
import test_outbound_reset
import test_planted_faults
import test_points_sum
import test_processors
import test_registers
import test_started_sum
import test_two_builds
from virtax import TODAY
from witness import save

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "results/witness-checks"
COUNTER = ROOT / "tests/hundred/count.py"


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


def sessions(run, case):
    """What stock_judge.py says today. In a run of k3s.py Postgres is a pod, and nothing stops and starts it by itself."""
    pods = "k3s" in json.loads((run / "images.json").read_text())
    checks = tuple(check for check in stock_judge.CHECKS if not pods or check is not stock_judge.started_again)
    with patch.object(stock_judge, "CHECKS", checks):
        return stock_judge.report(run, case)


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
            who, found = "stock_judge.py", sessions(run, row["case"])
            assert found == {k: row[k] for k in found} and record.rows(folders[0] / "verdict.json") == [found], folders[0]
        else:
            raise ValueError(f"{run}: no judge knows the row {row}")
        judged |= dict.fromkeys(folders, who)
    return judged


def of_a_loop(run):
    """Crashes one after the other have no case and no judge of a single round. Their counter says the same again. In a series that
    dies in other ways it looks for the first line of that death, and as_way.py of the series tells it which one."""
    way = run.parent / "programs/as_way.py"
    counter = [str(way), run.name.rsplit("-", 1)[0], "count"] if way.exists() else [str(COUNTER)]
    again = subprocess.run([sys.executable, "-I", *counter, str(run)], capture_output=True, text=True, cwd=ROOT)
    assert again.stdout + again.stderr == (run / "second-count.txt").read_text(encoding="utf-8") != "", run
    return COUNTER.name


def judged_by_its_raw(results, path):
    """A folder of results whose large files are packed has its own raw.py. tests/facts.py check has it unpack them and ask
    the judges again (raw.py again), so the files that lie here unpacked are not all of a round."""
    return (results / path.relative_to(results).parts[0] / "raw.py").is_file()


def of_all(results, checker):
    """Each folder with rows or a verdict that is not set aside, and who says the same of it today. One that no judge takes
    is an error."""
    def having(name):
        return [p.parent for p in sorted(results.rglob(name))
                if "superseded" not in p.relative_to(results).parts and not judged_by_its_raw(results, p)]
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
        elif (p / "heard-boot-0.txt").exists():  # A machine with three disks.
            assert said == disks_judge.report(p), p
            judged[p] = "disks_judge.py"
        elif p not in judged:
            raise ValueError(f"{p}: no judge knows this verdict")
        elif (p / "caller.jsonl").exists():  # This is what the caller said by itself.
            assert said["verdict"] != "PASS" or judge(p) == "PASS", p
    return judged


def test_every_counted_verdict_is_ours(checker, tmp_path):
    """A folder of results says only what the present judge says too, or it is set aside."""
    results = ROOT / "results"
    assert set(of_all(results, checker).values()) == {
        "judge.py", "stock_judge.py", "cluster_judge.py", "disks_judge.py", "both judges", "count.py"}
    stock = stock_judge.unpacked(results / "stock", tmp_path)
    assert len(stock) > 5 and all(len(of_a_run(run)) == 4 for run in stock.values())


def test_every_archive_is_of_a_series_that_is_judged_again():
    """What lies in an archive is not seen above. Each of these has a test or a program that unpacks it and asks its
    judge."""
    results = ROOT / "results"
    packed = {p.parent for p in results.rglob("*.tar*") if "superseded" not in p.relative_to(results).parts}
    known = {*test_away_sum.RECORDED, *test_away_crash_sum.RECORDED, *test_cluster_sum.RECORDED, test_two_builds.RECORDED,
             test_outbound_reset.RECORDED, test_nudge.RECORDED,
             *(test_died_sum.RECORDED / name for name in test_died_sum.SERIES),
             *(test_elsewhere_sum.RECORDED / name for name in test_elsewhere_sum.SERIES),
             test_below.RECORDED / "after-a-crash", test_below.RECORDED / "at-once", test_processors.RECORDED,
             *(test_planted_faults.RECORDED / name for name in test_planted_faults.SERIES),
             *test_points_sum.RECORDED, test_started_sum.RECORDED, test_late_stop.KEPT, test_machine_check.RECORDED, test_hardware_refusal.RECORDED,
             test_broken_pages.RECORDED,
             test_move_crash.RECORDED, test_move_crash.HELD, test_missed_freeze.RECORDED, test_node_line.RECORDED, test_kernels.RECORDED,
             test_dozens.RECORDED, test_images.RECORDED, test_moments.RECORDED,
             test_registers.PAGES["registers"], results / "stock", results / "k3s"}
    # Rounds of a side build. Its judges know them and those here do not: the page of the rounds says how they are asked again.
    known |= {*test_change_page.PACKED}
    # The rounds of a folder with its own raw.py: tests/facts.py check asks their judges again.
    known |= {folder for folder in packed if judged_by_its_raw(results, folder)}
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


def commits_page(repo, *rows, private=()):
    """docs/COMMITS.md as it is written: a row for each commit that has another id here, and those that are not here."""
    (repo / "docs").mkdir(exist_ok=True)
    text = ["| Named in the pages | In this repository | The files |", "|---|---|---|"]
    text += [f"| `{first[:12]}` | `{here[:12]}` | {files} |" for first, here, files in rows]
    if private:
        text += ["", "The pages also name these. They are lab commits, kept in my private repository: "
                 + ", ".join(f"`{one[:12]}`" for one in private) + "."]
    (repo / "docs/COMMITS.md").write_text("\n".join(text) + "\n")


def names_commit(raw, commit):
    change(raw, "meta.json", lambda rows: rows[0]["provenance"].update(commit=commit))


def test_a_commit_with_another_id_here_is_found_by_the_page(earlier, capsys):
    """The round names the id from before the history was published. The page has its id here, and one line says which was asked."""
    repo, raw, git = earlier
    here, first = git("rev-parse", "HEAD"), "a1" * 20
    names_commit(raw, first)
    with pytest.raises(ValueError, match="not in the history"):
        record.then(raw, repo)
    commits_page(repo, ("b2" * 20, "c3" * 20, "same files"), (first, here, "same files, tree `0123456789ab`"))
    commit, answers = record.then(raw, repo)
    assert commit == here and [a["reasons"] for a in answers] == [["no_crash_continuous"]] * 2
    said = capsys.readouterr().err.splitlines()
    assert len(said) == 1 and first[:12] in said[0] and here[:12] in said[0] and "same files" in said[0] and "docs/COMMITS.md" in said[0]
    # The sums decide here too: with another program than the round names, nothing is asked.
    change(raw, "meta.json", lambda rows: rows[0]["provenance"]["source_sha256"].update({"recheck.go": "0" * 64}))
    with pytest.raises(ValueError, match="recheck.go"):
        record.then(raw, repo)


def test_the_page_cannot_bring_a_program_of_a_stranger(earlier, tmp_path):
    """Also the id that the page gives has to be in our own history."""
    repo, raw, git = earlier
    ours, ran = git("rev-parse", "HEAD"), tmp_path / "ran"
    git("checkout", "-q", "-b", "stranger")
    with (repo / "tests/rounds/record.py").open("a") as f:
        f.write(f"\nPath({str(ran)!r}).touch()\n")
    git("commit", "-q", "-a", "-m", "not ours")
    theirs = git("rev-parse", "HEAD")
    change(raw, "meta.json", lambda rows: rows[0]["provenance"].update(
        commit="a1" * 20, source_sha256=run.sources(repo / "tests/rounds")))
    git("checkout", "-q", ours)
    commits_page(repo, ("a1" * 20, theirs, "same files"))
    with pytest.raises(ValueError, match="not in the history"):
        record.then(raw, repo)
    assert not ran.exists()


def test_a_commit_that_is_kept_in_private_is_called_so(earlier):
    """No fetch brings it, so nobody is told to try one."""
    repo, raw, git = earlier
    names_commit(raw, "d4" * 20)
    commits_page(repo, ("a1" * 20, git("rev-parse", "HEAD"), "same files"), private=["e5" * 20, "d4" * 20])
    with pytest.raises(ValueError, match="lab commit, kept in my private repository") as said:
        record.then(raw, repo)
    assert "d4" * 6 in str(said.value) and "unshallow" not in str(said.value)


def test_only_a_shallow_clone_is_told_to_get_the_rest(earlier, tmp_path):
    repo, raw, git = earlier
    git("commit", "-q", "--allow-empty", "-m", "one more")
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--depth", "1", repo.as_uri(), clone], check=True, capture_output=True)
    first = git("rev-parse", "HEAD~1")
    for named, page in ((first, []), ("a1" * 20, [("a1" * 20, first, "same files")])):
        names_commit(raw, named)
        commits_page(clone, *page)
        with pytest.raises(ValueError, match="not in the history.*git fetch --unshallow"):
            record.then(raw, clone)
    names_commit(raw, "f6" * 20)
    with pytest.raises(ValueError, match="not in the history") as said:
        record.then(raw, repo)
    assert "unshallow" not in str(said.value)


def test_the_page_of_this_repository_is_read_whole():
    """Each row of docs/COMMITS.md, and each commit that it calls private."""
    page = (ROOT / "docs/COMMITS.md").read_text(encoding="utf-8")
    rows = [line.split("`") for line in page.splitlines() if line.startswith("| `")]
    assert len(rows) >= 40 and all(record.elsewhere(row[1] + "0" * 28, ROOT)[0] == row[3] for row in rows)
    private = page.rsplit("kept in my private repository: ", 1)[1].split("`")[1::2]
    assert len(private) >= 10 and all(record.elsewhere(one + "0" * 28, ROOT) == (None, "private") for one in private)
    assert record.elsewhere("0" * 40, ROOT) == (None, None)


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
