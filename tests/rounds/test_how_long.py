"""The list of how long the first caller was answered: it takes the judge's word, and is only ever stricter."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent.parent / "results"


def listed(seconds, *folders):
    run = subprocess.run([sys.executable, "-I", HERE / "how_long.py", str(seconds), *folders], capture_output=True, text=True)
    return run.returncode, run.stdout.splitlines()


def test_the_recorded_rounds_were_asked_for_some_seconds():
    on, lost = RESULTS / "github-ours/job-1", RESULTS / "github-ours/lost-51678261218-30"
    code, lines = listed(9, on)
    assert code == 0 and lines[1].startswith("job-1 | AMD EPYC 9V45") and lines[1].endswith(" | 9.8 | 3.2"), lines
    code, lines = listed(600, on)
    assert code == 1 and lines[-1].startswith("0 of 1 went on"), lines
    code, lines = listed(9, on, lost)
    assert code == 1 and "| LOST As You Were" in lines[2] and lines[2].split(" | ")[3] == "19.7" and float(lines[2].split(" | ")[4]) > 150, lines
    assert lines[-1].startswith("1 of 2 went on") and "; 1 did not, and 0 show nothing" in lines[-1]


def test_what_is_no_round_of_ours_with_a_crash_shows_nothing(tmp_path):
    for folder in (RESULTS / "plain-1", RESULTS / "plain-calm", tmp_path):
        code, lines = listed(1, folder)
        assert code == 2 and lines[-1].endswith("0 did not, and 1 show nothing"), lines
    assert listed(9, RESULTS / "github-ours/job-1", RESULTS / "github-ours/job-1")[0] == 2


def test_a_caller_who_heard_nothing_for_minutes_did_not_go_on(tmp_path):
    """The judge says CARRIED ON of it, with how long that was."""
    folder = tmp_path / "ours-1"
    shutil.copytree(RESULTS / "github-ours/job-1", folder)
    meta = json.loads((folder / "meta.json").read_text())
    rows = [json.loads(line) for line in (folder / "caller.jsonl").read_text().splitlines()]
    late = [x for x in rows if x["ns"] > meta["crash_ns"] + 5e9]
    assert len(late) > 40
    for x in rows[rows.index(late[1]):]:  # the last seconds come two minutes later
        x["ns"] += 121 * 10 ** 9
    (folder / "caller.jsonl").write_text("".join(json.dumps(x) + "\n" for x in rows))
    names = [line.split("  ", 1)[1] for line in (folder / "SHA256SUMS").read_text().splitlines()]
    (folder / "SHA256SUMS").write_text("".join(f"{hashlib.sha256((folder / name).read_bytes()).hexdigest()}  {name}\n" for name in names))
    code, lines = listed(60, folder)
    assert "| CARRIED ON As You Were" in lines[1] and code == 1 and lines[-1].startswith("0 of 1 went on"), lines
