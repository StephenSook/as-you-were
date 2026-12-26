"""What again.py writes about kept crashes comes out of their raw files, not out of what was written before."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest

import again
from conftest import change, renew
import record

RESULTS = Path(__file__).resolve().parents[2] / "results"
COMMIT = "a" * 40
WENT_ON, ON_DISK = "vx-went-on-qemu-plain-aaaaaaaa", "vx-confirmed-before-on-disk-qemu-plain-aaaaaaaa"


def keep(kept, run, commit=COMMIT):
    """One of our older crashes in the form of today, as if run.py had made it so. This is a test of again.py and no
    result."""
    shutil.copytree(RESULTS / "superseded" / kept / "judged", run)
    renew(crash(run))
    change(run, "rounds.jsonl", lambda rows: [row.update(key_scan="checked") for row in rows])
    made_with(run, commit=commit)
    return run


def made_with(run, meta=(), **provenance):
    for folder in run.glob("*-*"):
        if (folder / "meta.json").exists():
            change(folder, "meta.json", lambda rows: (rows[0].update(meta), rows[0]["provenance"].update(provenance)))


@pytest.fixture
def two(tmp_path):
    """One crash that the judges cannot decide and that was set aside, and one after which the machine went on."""
    keep("vx-a-2", tmp_path / "superseded/vx-a-2/judged")
    keep("vx-e-2", tmp_path / "vx/e-2/judged")
    return tmp_path / "vx"


def crash(judged):
    folder, = judged.glob("*-panic")
    return folder


def facts(text):
    return {f["id"]: f["value"] for f in (json.loads(line[5:]) for line in text.splitlines() if line.startswith("FACT "))}


def counts(text):
    """How many of how many went on, by the name of the number."""
    lines = [json.loads(line[5:]) for line in text.splitlines() if line.startswith("FACT ")]
    return {f["id"]: (f["value"], f["n"]) for f in lines if "-went-on-" in f["id"]}


def row(text, name):
    line, = [line.split() for line in text.splitlines() if line.split()[:1] == [name]]
    return line


def test_the_silence_and_the_wait_after_it_are_two_numbers(two, checker):
    """A request that was on its way in the crash waits for the whole silence. It says nothing of what came later."""
    text = again.again(two, checker)
    assert facts(text) == {"vx-silence-e-2": 2486, "vx-later-e-2": 951, WENT_ON: 1, ON_DISK: 67}


def writes(text):
    line, = [json.loads(line[5:]) for line in text.splitlines() if ON_DISK in line]
    return line["value"], line["n"], line["unit"]


def test_only_what_was_confirmed_before_the_crash_had_to_be_on_the_disk(two, checker):
    """The two crashes together, although the machine did not go on after one of them."""
    counted = []
    for run in (two.parent / "superseded/vx-a-2/judged", two / "e-2/judged"):
        seen, = [e["data"]["seen_ms"] for e in record.rows(crash(run) / "events.jsonl") if e["step"] == "panic"]
        times = [a["t_ms"] for a in record.rows(crash(run) / "guest.jsonl")]
        counted.append(sum(t <= seen for t in times))
        assert counted[-1] < len(times)
    text = again.again(two, checker)
    assert writes(text) == (sum(counted), sum(counted), "writes")


def test_a_disk_without_the_confirmed_writes_and_one_that_was_not_read(tmp_path, checker):
    """A crash of virtax alone took all of them. After another one nothing was read, so it is in neither number."""
    for n in (1, 2):
        run = tmp_path / f"vx/p-{n}/judged"
        shutil.copytree(RESULTS / "witness-checks", run, ignore=lambda folder, names: [
            name for name in names if name.endswith(("-live", "-restart")) or name.endswith("-panic") and name != f"{n}-panic"])
        for file in ("cases.json", "rounds.jsonl"):
            rows = json.loads((run / file).read_text()) if file == "cases.json" else record.rows(run / file)
            rows = [row for row in rows if (row["round"], row["case"]) == (n, "panic")]
            (run / file).write_text(json.dumps(rows) if file == "cases.json" else json.dumps(rows[0]) + "\n")
        made_with(run, commit=COMMIT)
    assert writes(again.again(tmp_path / "vx", checker)) == (0, 86, "writes")
    change(crash(tmp_path / "vx/p-2/judged"), "events.jsonl", lambda rows: [
        row["data"].update(devices=None) for row in rows if row["step"] == "inspection"])
    assert writes(again.again(tmp_path / "vx", checker)) == (0, 68, "writes, the disk was read after 1 of 2 crashes")


def test_the_time_of_a_new_connection_is_a_number_of_its_own(two, checker):
    """Only a crash after which the machine went on has one. Rounds of form 5 did not measure it."""
    def ask(lines):
        panic, first = [next(row for row in lines if row["step"] == step) for step in ("panic", "open")]
        seen = panic["data"]["seen_ms"]
        lines.insert(lines.index(panic) + 1, dict(panic, step="new_connection", text="new_connection", data=dict(
            began_ms=seen + 2000, answered_ms=seen + 2040, tries=6, boot=first["data"]["boot"], word_ok=True)))
        for n, row in enumerate(lines, 1):
            row["line"] = n
        ask.took = seen + 2040 - panic["data"]["asked_ms"]
    before = facts(again.again(two, checker))
    change(crash(two / "e-2/judged"), "events.jsonl", ask)
    assert facts(again.again(two, checker)) == {**before, "vx-new-e-2": ask.took}
    lose(crash(two / "e-2/judged") / "guest.jsonl")
    assert "vx-new-e-2" not in facts(again.again(two, checker))


def test_a_crash_that_was_set_aside_still_counts(two, checker):
    text = again.again(two, checker)
    assert row(text, "a-2*")[1:4] == ["INCOMPLETE", "INCOMPLETE", "no"] and row(text, "e-2")[1:4] == ["PASS", "PASS", "yes"]
    assert counts(text) == {WENT_ON: (1, 2)}


def test_a_crash_in_an_older_form_is_named_and_makes_no_number(two, checker):
    shutil.copytree(RESULTS / "superseded/vx-g-1/judged", two.parent / "superseded/vx-g-1/judged")
    text = again.again(two, checker)
    assert counts(text) == {WENT_ON: (1, 2)} and "than their files have: g-1\n" in text
    shutil.rmtree(two / "e-2")
    shutil.rmtree(two.parent / "superseded/vx-a-2")
    assert facts(again.again(two, checker)) == {}


def test_a_failure_in_an_older_form_still_counts(two, checker):
    kept = shutil.copytree(RESULTS / "superseded/vx-g-1/judged", two / "g-1/judged")
    made_with(kept, commit=COMMIT)
    lose(crash(kept) / "guest.jsonl")
    assert counts(again.again(two, checker)) == {WENT_ON: (1, 3)}


def test_a_crash_after_which_nothing_came_back_counts(two, checker):
    """The caller wrote its last line about the server only at the end, so there is none. The order to crash was given."""
    lost = shutil.copytree(two / "e-2/judged", two / "e-3/judged")
    events = crash(lost) / "events.jsonl"
    renamed(lost)
    (crash(lost) / "meta.json").unlink()
    lines = events.read_text().splitlines(keepends=True)
    order, = [i for i, line in enumerate(lines) if json.loads(line)["step"] == "dispatch"]
    events.write_text("".join(lines[: order + 1]) + lines[order + 1][:40])  # The caller was ended while it wrote.
    text = again.again(two, checker)
    assert row(text, "e-3")[1:4] == ["-", "-", "no"] and "broke_off_after_the_order_to_crash" in text
    assert counts(text) == {WENT_ON: (1, 3)}
    # Without the other rounds of its run nothing says what it was made with. It is not left out for that.
    for folder in lost.glob("*-*"):
        (folder / "meta.json").unlink(missing_ok=True)
    text = again.again(two, checker)
    assert counts(text) == {WENT_ON: (1, 3)} and "nothing says what it was made with: e-3\n" in text


def renamed(run):
    """Another round, though all else in it is the same."""
    event = crash(run) / "events.jsonl"
    old = json.loads(event.read_text().splitlines()[1])["data"]["event_id"]
    for file in crash(run).iterdir():
        file.write_text(file.read_text().replace(old, old[::-1]))


def test_the_kept_crash_that_broke_off_counts(two, checker):
    """What became of its machines stands beside it, in words."""
    kept = shutil.copytree(RESULTS / "superseded/vx-memory/judged", two / "memory/judged")
    assert not (crash(kept) / "meta.json").exists()
    assert counts(again.again(two, checker)) == {WENT_ON: (1, 2), "vx-went-on-qemu-ea1f77ab-0eb31375": (0, 1)}


def test_a_round_that_ended_before_the_order_to_crash_does_not_count(two, checker):
    early = shutil.copytree(two / "e-2/judged", two / "e-3/judged")
    renamed(early)
    (crash(early) / "meta.json").unlink()
    change(crash(early), "events.jsonl", lambda rows: rows.__delitem__(slice(2, None)))
    text = again.again(two, checker)
    assert counts(text) == {WENT_ON: (1, 2)} and "no order to crash was given: e-3\n" in text
    # The run ended before it came to its crash.
    shutil.rmtree(crash(early))
    change(early, "rounds.jsonl", lambda rows: rows.pop())
    text = again.again(two, checker)
    assert counts(text) == {WENT_ON: (1, 2)} and row(text, "e-3")[-1] == "not_begun"


def test_two_crashes_of_one_run_are_two(two, checker):
    run = two / "e-2/judged"
    second = keep("vx-f-1", two / "other")
    lose(crash(second) / "guest.jsonl")
    shutil.move(crash(second), run / "2-panic")
    for name in ("cases.json", "rounds.jsonl"):
        ours, theirs = ((folder / name).read_text() for folder in (run, second))
        (run / name).write_text(ours + theirs if name == "rounds.jsonl" else json.dumps(json.loads(ours) + json.loads(theirs)))
    shutil.rmtree(second)
    text = again.again(two, checker)
    assert row(text, "e-2.1")[3] == "yes" and row(text, "e-2.2")[3] == "no"
    assert counts(text) == {WENT_ON: (1, 3)} and "vx-silence-e-2.1" in facts(text)


@pytest.mark.parametrize("other,name", [
    (dict(commit="b" * 40), "vx-went-on-qemu-plain-bbbbbbbb"),
    (dict(build="c" * 40), "vx-went-on-qemu-cccccccc-aaaaaaaa"),
    (dict(meta=dict(rig="metal")), "vx-went-on-metal-plain-aaaaaaaa")])
def test_what_was_made_otherwise_is_another_number(two, checker, other, name):
    made_with(two.parent / "superseded/vx-a-2/judged", **other)
    assert counts(again.again(two, checker)) == {WENT_ON: (1, 1), name: (0, 1)}


def test_one_crash_under_two_names(two, checker):
    shutil.copytree(two / "e-2", two / "e-3")
    with pytest.raises(ValueError, match="kept twice"):
        again.again(two, checker)


@pytest.mark.parametrize("name", ["cases.json", "rounds.jsonl"])
def test_a_folder_that_does_not_fit_its_run(two, checker, name):
    """A crash that the plan does not know, and one of which only the line is left."""
    if name == "cases.json":
        (two / "e-2/judged/cases.json").write_text("[]")
    else:
        shutil.rmtree(crash(two / "e-2/judged"))
    with pytest.raises(ValueError, match="do not fit together"):
        again.again(two, checker)


def test_a_machine_that_was_helped_did_not_go_on_by_itself(two, checker):
    change(crash(two / "e-2/judged"), "meta.json", lambda rows: rows[0].update(by_hand=["restarted a program"]))
    text = again.again(two, checker)
    assert row(text, "e-2")[1:4] == ["PASS", "PASS", "no"] and "helped_by_hand" in text
    assert facts(text) == {WENT_ON: 0, ON_DISK: 67}


@pytest.mark.parametrize("line", [
    dict(hits=0), dict(verdict="INCOMPLETE"), dict(key_scan="FOUND"), dict(console_scan="unchecked"), dict(confirmed=1), None])
def test_a_pass_that_run_py_did_not_count(two, checker, line):
    def edit(rows):
        last = next(row for row in rows if row["case"] == "panic")
        last.update(line) if line else rows.remove(last)
    change(two / "e-2/judged", "rounds.jsonl", edit)
    text = again.again(two, checker)
    assert facts(text) == {WENT_ON: 0, ON_DISK: 67} and counts(text) == {WENT_ON: (0, 2)}
    assert row(text, "e-2")[-1] == "run_py_did_not_count_it"


def lose(answers):
    """One answer in the middle never came."""
    lines = answers.read_text().splitlines(keepends=True)
    answers.write_text("".join(lines[:60] + lines[61:]))


def test_a_caller_that_stopped_asking_says_nothing_of_later(two, checker, monkeypatch):
    monkeypatch.setattr(again, "UNTIL", 60_000)
    assert "vx-later-e-2" not in facts(again.again(two, checker))


def test_a_lost_answer_is_seen(two, checker):
    lose(crash(two / "e-2/judged") / "guest.jsonl")
    assert facts(again.again(two, checker)) == {WENT_ON: 0, ON_DISK: 67}


def test_a_number_that_somebody_typed_is_seen(two):
    again.main(two, False)
    again.main(two, True)
    file = two / "again.txt"
    file.write_text(file.read_text().replace("2486", "1486"))
    with pytest.raises(SystemExit, match="differs"):
        again.main(two, True)


def test_kept_crashes_that_nobody_asked_about(two):
    """A text can then count without them. tests/facts.py is run by the check of every commit."""
    shutil.copytree(two, two.parent / "results/vx")
    said = subprocess.run([sys.executable, Path(__file__).parents[1] / "facts.py", "check"], cwd=two.parent,
                          capture_output=True, text=True)
    assert said.returncode == 1 and "results/vx has crashes and no again.txt" in said.stderr


def listed(root, judged, **other):
    """What run.py puts into its list before it gives this order to crash."""
    trial, = [t for t in json.loads((judged / "cases.json").read_text()) if t["case"] == "panic"]
    steps = [json.loads(line) for line in (crash(judged) / "events.jsonl").read_text().splitlines()]
    meta = json.loads((crash(judged) / "meta.json").read_text())
    line = dict(run=judged.parent.name, round=trial["round"], event_id=steps[1]["data"]["event_id"], rig="qemu",
                virtax=meta["virtax"], build=None, commit=COMMIT) | other
    with (root / "orders.jsonl").open("a") as f:
        f.write(json.dumps(line) + "\n")


def test_an_order_whose_files_are_not_here_counts(two, checker):
    """The list says it. A crash that nobody wants to show cannot fall out of the number any more."""
    listed(two, two / "e-2/judged")
    before = again.again(two, checker)
    listed(two, two / "e-2/judged", run="e-7", event_id="7" * 32)
    listed(two, two / "e-2/judged", run="e-8", event_id="8" * 32, commit="b" * 40)
    text = again.again(two, checker)
    assert row(text, "e-7")[1:4] == ["-", "-", "no"] and row(text, "e-7")[-1] == "its_files_are_not_here"
    assert counts(before) == {WENT_ON: (1, 2)}
    assert counts(text) == {WENT_ON: (1, 3), "vx-went-on-qemu-plain-bbbbbbbb": (0, 1)}


def test_one_name_for_two_numbers(two, checker):
    """Two versions of virtax with one commit of ours. Neither number may stand for the other."""
    listed(two, two / "e-2/judged", run="e-7", event_id="7" * 32, virtax="vx 0.9.9, built from it.")
    with pytest.raises(ValueError, match="two numbers"):
        again.again(two, checker)


def test_the_order_of_a_crash_that_was_set_aside(two, checker):
    """It is known by the name of the round, not by that of the folder."""
    listed(two, two.parent / "superseded/vx-a-2/judged", run="any")
    assert counts(again.again(two, checker)) == {WENT_ON: (1, 2)}


def test_a_crash_that_is_not_in_the_list(two, checker):
    """run.py puts each one there, so somebody took it out, or the list of another computer is missing."""
    change(crash(two / "e-2/judged"), "meta.json", lambda rows: rows[0].update(schema=6))
    with pytest.raises(ValueError, match="orders.jsonl"):
        again.again(two, checker)
    listed(two, two / "e-2/judged")
    again.again(two, checker)
    listed(two, two / "e-2/judged")
    with pytest.raises(ValueError, match="twice"):
        again.again(two, checker)


def test_a_folder_without_a_crash(tmp_path, checker):
    with pytest.raises(ValueError, match="no crash"):
        again.again(tmp_path, checker)


KILLED = ("2026-12-24T08:11:26+00:00 kernel: oom-kill:constraint=CONSTRAINT_NONE,global_oom,"
          "task_memcg=/quiet.slice/run-1.scope,task=qemu-system-x86,pid=1,uid=0")
OTHER = KILLED.replace("/quiet.slice/run-1.scope,task=qemu-system-x86,pid=1,", "/user.slice,task=rustc,pid=77,")


def ended(root, run, *said, tmp, began="2026-12-24T08:08:00+00:00"):
    """What next.sh play does when the command for one round ends with 75. The folder of the run has its name there."""
    (tmp / "said").write_text("\n".join(("memory free at the start: 17 GB", *said)) + "\n")
    return subprocess.run([sys.executable, again.__file__, "--ended", root / "orders.jsonl", run, tmp / "said", began,
                           root / run / "judged"], capture_output=True, text=True)


def dated(run, date):
    change(crash(run), "meta.json", lambda rows: rows[0]["provenance"].update(date_utc=date))


def test_a_round_in_which_the_computer_under_the_server_had_no_memory(two, checker, tmp_path):
    """Here it was virtax alone. That it did not go on then would be a point for us that nobody made, so the round keeps
    its line and is in no number."""
    listed(two, two / "e-2/judged", qemu_pid=1, caller_pid=2)
    dated(two / "e-2/judged", "2026-12-24T08:09:00+00:00")
    assert counts(again.again(two, checker)) == {WENT_ON: (1, 2)}
    assert ended(two, "e-2", "NOT A RESULT: the kernel killed a process of this half for lack of memory:",
                 KILLED.replace(" kernel", " a-name kernel", 1), OTHER.replace(" kernel", " a-name kernel", 1),
                 tmp=tmp_path).returncode == 0
    # The folder can be published. The name of the computer is not in it, and nothing of what else ran there.
    assert (two / "e-2/judged/kernel.txt").read_text() == KILLED + "\n"
    assert "a-name" not in (two / "orders.jsonl").read_text()
    text = again.again(two, checker)
    assert counts(text) == {WENT_ON: (0, 1)} and "silence-e-2" not in text
    assert row(text, "e-2")[1:4] == ["PASS", "PASS", "-"] and row(text, "e-2")[-1] == "no_result:lack_of_memory"
    assert "Neither for nor against, because the computer under the server had no memory left: e-2\n" in text
    # Its files have to be there all the same.
    shutil.move(two / "e-2", tmp_path / "e-2")
    shutil.copytree(two.parent / "superseded/vx-a-2", two / "a-9")
    renamed(two / "a-9/judged")
    listed(two, two / "a-9/judged")
    text = again.again(two, checker)
    assert row(text, "e-2")[-1] == "its_files_are_not_here" and counts(text) == {WENT_ON: (0, 3)}


@pytest.mark.parametrize("began, said", (
    ("2026-12-24T08:08:00+00:00", ["NOT A RESULT: somebody says so"]),
    ("2026-12-24T08:12:00+00:00", ["NOT A RESULT: the kernel did it some other time", KILLED]),
    ("2026-12-24T08:08:00+00:00", ["NOT A RESULT: the kernel ended a program of another one", KILLED.replace("=1,", "=13,")]),
    ("2026-12-24T08:08:00+00:00", ["the round failed", KILLED])))
def test_a_crash_is_not_taken_out_of_the_number_without_the_line_of_the_kernel(two, checker, tmp_path, began, said):
    """It has to name the server of this very round, or its caller. Others may work on that computer in the same minute."""
    listed(two, two / "e-2/judged", qemu_pid=1, caller_pid=2)
    done = ended(two, "e-2", *said, tmp=tmp_path, began=began)
    assert done.returncode == 1 and "stays in the number" in done.stderr
    assert counts(again.again(two, checker)) == {WENT_ON: (1, 2)}


@pytest.mark.parametrize("said, date, pid, changed", (
    (["NOT A RESULT: of another round", KILLED], "2026-12-24T08:07:00+00:00", 1, None),
    (["NOT STARTED: 9 GB of memory free after 20 minutes, 16 are needed"], "2026-12-24T08:09:00+00:00", 1, None),
    (["NOT A RESULT: the line is of another program now", KILLED], "2026-12-24T08:09:00+00:00", 1, ("=1,", "=3,")),
    (["NOT A RESULT: the line is of another time now", KILLED], "2026-12-24T08:09:00+00:00", 1, ("T08:11", "T07:11"))))
@pytest.mark.parametrize("finished", (True, False))
def test_a_line_that_does_not_fit_its_crash(two, checker, tmp_path, said, date, pid, changed, finished):
    listed(two, two / "e-2/judged", at=date, qemu_pid=pid, caller_pid=2)
    dated(two / "e-2/judged", date)
    if not finished:
        (crash(two / "e-2/judged") / "meta.json").unlink()
    assert ended(two, "e-2", *said, tmp=tmp_path).returncode == 0
    if changed:
        kernel = two / "e-2/judged/kernel.txt"
        kernel.write_text(kernel.read_text().replace(*changed))
    with pytest.raises(ValueError, match="e-2 .* no result"):
        again.again(two, checker)


def test_a_failed_round_beside_a_program_that_the_kernel_ended(two, checker, tmp_path):
    """A build may end in the minute in which a machine of ours is lost. That stays a loss."""
    lost = shutil.copytree(two / "e-2/judged", two / "e-3/judged")
    renamed(lost)
    listed(two, lost, qemu_pid=1, caller_pid=2, at="2026-12-24T08:09:00+00:00")
    (crash(lost) / "meta.json").unlink()
    assert ended(two, "e-3", "NOT A RESULT: the kernel killed a process:", OTHER, tmp=tmp_path).returncode == 1
    assert not (lost / "kernel.txt").exists()
    text = again.again(two, checker)
    assert counts(text) == {WENT_ON: (1, 3)} and row(text, "e-3")[3] == "no"


def other_guest(folder):
    def boot(rows):
        for row in rows:
            if row["step"] == "inspection":
                row["data"]["boot"] = "00000000-0000-4000-8000-000000000000"
    change(folder, "events.jsonl", boot)


@pytest.mark.parametrize("wrong, words", (
    (None, ["PASS", "PASS"]), (other_guest, ["FAIL", "FAIL"]), (lambda folder: (folder / "meta.json").unlink(), ["-", "-"])))
def test_no_order_to_crash_our_build_leaves_the_number(tmp_path, checker, wrong, words):
    """The machine can be lost first, and the kernel ends the server a minute later. The list cannot tell the two apart."""
    root = tmp_path / "vx"
    for name in ("h-1", "h-2"):
        shutil.copytree(RESULTS / "vx" / name, root / name)
    before = counts(again.again(root, checker))
    listed(root, root / "h-2/judged", qemu_pid=1, caller_pid=2, at="2026-12-24T08:09:00+00:00")
    dated(root / "h-2/judged", "2026-12-24T08:09:00+00:00")
    if wrong:
        wrong(crash(root / "h-2/judged"))
    assert ended(root, "h-2", "NOT A RESULT: the kernel killed a process of this half for lack of memory:", KILLED,
                 tmp=tmp_path).returncode == 0
    text = again.again(root, checker)
    assert list(before.values()) == [(2, 2)] and counts(text) == {name: (1, 2) for name in before}
    assert row(text, "h-2")[1:4] == [*words, "no"] and row(text, "h-2")[-1] == "no_result:lack_of_memory"
    assert "silence-h-2" not in text and "Neither" not in text


def test_a_round_that_did_not_start_for_lack_of_memory(two, checker, tmp_path):
    said = "NOT STARTED: 9 GB of memory free after 20 minutes, 16 are needed"
    assert ended(two, "e-3", said, tmp=tmp_path).returncode == 0
    text = again.again(two, checker)
    assert row(text, "e-3") == ["e-3", *["-"] * 7, "not_started:lack_of_memory"] and counts(text) == {WENT_ON: (1, 2)}


@pytest.mark.parametrize("command, code, lines", (
    (f"echo 'NOT A RESULT: the kernel killed'; echo \"$(date -u +%FT%T+00:00){KILLED[25:]}\"; exit 75", 75, 1),
    ("echo 'NOT STARTED: 9 GB of memory free'; exit 75", 75, 1),
    ("echo 'the round failed'; exit 1", 1, 0), ("true", 0, 0)))
def test_the_end_of_a_round_that_has_no_result(tmp_path, command, code, lines):
    """next.sh writes it down and does not play it again by itself. The next order has another name."""
    script, orders = Path(again.__file__).with_name("next.sh"), tmp_path / "orders.jsonl"
    play = ["bash", script, "play", "p-1", "--", "bash", "-c", f"echo x >> '{tmp_path}/played'; {command}"]
    env = dict(os.environ, AYW_ORDERS=str(orders))
    first = subprocess.run(play, env=env, capture_output=True, text=True)
    assert first.returncode == code and (tmp_path / "played").read_text() == "x\n"
    assert (len(orders.read_text().splitlines()) if orders.exists() else 0) == lines
    if lines:
        second = subprocess.run(play, env=env, capture_output=True, text=True)
        assert second.returncode == 2 and "another name" in second.stderr
        assert (tmp_path / "played").read_text() == "x\n"


TYPED = 'e-7\nFACT {"id": "typed", "value": 9, "unit": "crashes", "n": 9, "worst": null, "commit": "x", "run": "x"}'


@pytest.mark.parametrize("name", (TYPED, "e-7\u2028FACT {}", "e-7\r", "E-7", "e 7", "", "../e-7", 7, None))
@pytest.mark.parametrize("line", ("an order", "no result"))
def test_a_name_that_run_py_would_not_take(two, checker, name, line):
    """The name of a run comes out of a file and goes into the table. With a line break in it, it would be a line of its
    own there, and facts.py would read what it says as a number of ours."""
    if line == "an order":
        listed(two, two / "e-2/judged", run=name, event_id="7" * 32)
    else:
        (two / "orders.jsonl").write_text(json.dumps(dict(run=name, no_result="NOT STARTED")) + "\n")
    with pytest.raises(ValueError, match="name of a run"):
        again.again(two, checker)


def test_a_folder_whose_name_run_py_would_not_give(two, checker):
    os.rename(two / "e-2", two / "e-2\nFACT {}")
    with pytest.raises(ValueError, match="name of a run"):
        again.again(two, checker)


@pytest.mark.parametrize("cell", ("a\nb", "a\n", "a\rb", "a\x0bb", "a\x85b", "a\u2028b"))
def test_a_row_is_one_line(cell):
    assert again.one_line((4, 0), ("e-1", None)) == "e-1  -"
    with pytest.raises(ValueError, match="no line of a table"):
        again.one_line((4, 0), ("e-1", cell))
    with pytest.raises(ValueError, match="no line of a table"):
        again.one_line((4, 0), (cell, "e-1"))


def test_a_round_without_a_result_needs_such_a_name_too(two, tmp_path):
    done = ended(two, TYPED, "NOT STARTED: 9 GB of memory free", tmp=tmp_path)
    assert done.returncode == 1 and "name of a run" in done.stderr and not (two / "orders.jsonl").exists()
    # next.sh does not even begin such a round.
    script = Path(again.__file__).with_name("next.sh")
    done = subprocess.run(["bash", script, "play", TYPED, "--", "touch", tmp_path / "played"], capture_output=True, text=True)
    assert done.returncode == 2 and "name of a run" in done.stderr and not (tmp_path / "played").exists()


def test_without_go_it_says_so_in_one_line(tmp_path):
    """The second judge is built with Go. Whoever does not have it is told that, and does not get a traceback."""
    done = subprocess.run([sys.executable, Path(again.__file__), RESULTS / "vx", "--check"], capture_output=True, text=True,
                          env=dict(os.environ, PATH=str(tmp_path)))
    assert done.returncode == 1 and done.stdout == ""
    assert done.stderr == record.NO_GO + "\n"
