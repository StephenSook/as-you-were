"""The list of how long the first caller was answered: it takes the judge's word, and is only ever stricter."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent.parent / "results"
ON, LOST = RESULTS / "github-ours/job-1", RESULTS / "github-ours/lost-51678261218-30"


def listed(seconds, *folders):
    """Its exit code, the lines of the rounds, and what was counted by the name of the processor."""
    run = subprocess.run([sys.executable, "-I", HERE / "how_long.py", str(seconds), *folders], capture_output=True, text=True)
    rounds, counted = run.stdout.split("\n\n")
    return run.returncode, rounds.splitlines()[1:], dict(line.split(": ", 1) for line in counted.splitlines()[1:])


def counts(rounds, on=0, lost=0, silent=0, nothing=0):
    return f"rounds {rounds}, judged crashes {on + lost}: went on {on}, lost {lost}, silent without a crash {silent}, no verdict {nothing}"


def changed(folder, tmp_path, change):
    """A copy of a recorded round with other lines of the first caller, and new check sums over it."""
    folder = Path(shutil.copytree(folder, tmp_path / "changed"))
    rows = [json.loads(line) for line in (folder / "caller.jsonl").read_text().splitlines()]
    change(rows, json.loads((folder / "meta.json").read_text())["crash_ns"])
    (folder / "caller.jsonl").write_text("".join(json.dumps(x) + "\n" for x in rows))
    summed(folder, [line.split("  ", 1)[1] for line in (folder / "SHA256SUMS").read_text().splitlines()])
    return folder


def broke_off(folder, tmp_path, change):
    """The same, and no crash was ordered in it."""
    folder = changed(folder, tmp_path, change)
    meta = json.loads((folder / "meta.json").read_text())
    (folder / "meta.json").write_text(json.dumps({"broke_off": "the machine did not go on answering before the crash", "no_crash": True,
                                                  **{name: meta[name] for name in ("processor", "value", "virtax", "ours")}}))
    (folder / "console-1.txt").write_text("")
    summed(folder, ["start.jsonl", "caller.jsonl", "console-1.txt", "faults.txt", "meta.json"])
    return folder


def summed(folder, names):
    (folder / "SHA256SUMS").write_text("".join(f"{hashlib.sha256((folder / name).read_bytes()).hexdigest()}  {name}\n" for name in names))


def test_the_recorded_rounds():
    code, lines, counted = listed(9, ON)
    assert code == 0 and lines[0].startswith("job-1 | AMD EPYC 9V45") and lines[0].endswith(" | 9.8 | 3.2 | 5.9"), lines
    code, lines, counted = listed(9, ON, LOST)
    assert code == 1 and "| LOST As You Were" in lines[1] and lines[1].endswith(" | 19.7 | 152.6 | 13.1"), lines
    assert counted == {"all": counts(2, on=1, lost=1), "AMD EPYC 9V45 96-Core Processor": counts(1, on=1), "AMD EPYC 7763 64-Core Processor": counts(1, lost=1)}


def test_one_that_was_told_to_stop_too_early_is_neither_lost_nor_counted_as_one_that_went_on():
    code, lines, counted = listed(600, ON)
    assert code == 2 and "| asked for 9.8 s only: CARRIED ON" in lines[0] and counted["all"] == counts(1, nothing=1), lines
    # The lost one was asked for a shorter time than that as well, and that is no way out for it.
    code, lines, counted = listed(600, LOST)
    assert code == 1 and "only" not in lines[0] and counted["all"] == counts(1, lost=1), lines


def test_a_connection_that_ends_before_its_time_is_lost(tmp_path):
    """Its last question stays open, and it ends as one that broke, as in the lost round. There was time to ask for longer."""
    def breaks(rows, _):
        del rows[-2]
        rows[-1] = {"ns": rows[-1]["ns"], "end": "TimeoutError: no answer", "unconfirmed": 11}

    code, lines, counted = listed(600, changed(ON, tmp_path, breaks))
    assert code == 1 and "| LOST" in lines[0] and counted["all"] == counts(1, lost=1), lines


def test_what_the_judge_calls_lost_stays_so_when_the_caller_was_told_to_stop(tmp_path):
    def wrong(rows, crash):
        next(x for x in rows if x["ns"] > crash + 5e9 and "answer" in x)["answer"]["proof"] = "0" * 64

    folder = changed(ON, tmp_path, wrong)
    assert '"end": "time is over"' in (folder / "caller.jsonl").read_text()
    code, lines, counted = listed(600, folder)
    assert code == 1 and "| LOST" in lines[0] and counted["all"] == counts(1, lost=1), lines


def test_a_caller_who_heard_nothing_for_minutes_did_not_go_on(tmp_path):
    """The judge says CARRIED ON of it, with how long that was."""
    def waits(rows, crash):
        late = [x for x in rows if x["ns"] > crash + 5e9 and "answer" in x]
        assert len(late) > 40
        for x in rows[rows.index(late[1]):]:  # the last seconds come two minutes later
            x["ns"] += 121 * 10 ** 9

    folder = changed(ON, tmp_path, waits)
    for seconds in (60, 600):
        code, lines, counted = listed(seconds, folder)
        assert "| CARRIED ON As You Were" in lines[0] and code == 1 and counted["all"] == counts(1, lost=1), lines


def test_one_that_fell_silent_without_a_crash_has_a_number_of_its_own(tmp_path):
    """As plain.sh leaves such a round: it broke off before the order to crash."""
    def silent(rows, crash):
        del rows[next(i for i, x in enumerate(rows) if "asked" in x and x["ns"] > crash - 1e9) + 1:]
        rows.append({"ns": rows[-1]["ns"] + 121 * 10 ** 9, "end": "TimeoutError: no answer", "unconfirmed": 11})

    code, lines, counted = listed(9, ON, broke_off(ON, tmp_path, silent))
    assert code == 1 and "| SILENT WITHOUT A CRASH As You Were" in lines[1] and counted["all"] == counts(2, on=1, silent=1), lines
    assert counted["AMD EPYC 9V45 96-Core Processor"] == counts(2, on=1, silent=1)


def test_what_is_no_round_of_ours_with_a_crash_shows_nothing(tmp_path):
    for folder in (RESULTS / "plain-1", RESULTS / "plain-calm", tmp_path):
        code, lines, counted = listed(1, folder)
        assert code == 2 and counted["all"] == counts(1, nothing=1), lines
    code, lines, counted = listed(9, ON, ON)
    assert code == 2 and counted["all"] == counts(2, on=1, nothing=1), lines


def test_the_number_of_the_computer_is_in_the_line(tmp_path):
    shutil.copytree(ON, tmp_path / "try-17/ours-1")
    assert listed(9, tmp_path / "try-17/ours-1")[1][0].startswith("try-17/ours-1 | AMD EPYC 9V45")
