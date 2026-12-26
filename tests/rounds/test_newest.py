"""The rounds with virtax alone, of a newer release than the one that our build is made from: their raw files are counted again, and
the page and the facts say that."""
import json
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parent.parent.parent
FOLDER = ROOT / "results/github-plain-0.1.21"
JOBS = sorted(FOLDER.glob("job-?"))
LOST = "connection reset, boot id different, value gone"


def test_the_rounds_of_the_newest_release_say_what_stands_beside_them():
    run = subprocess.run([sys.executable, "-I", ROOT / "tests/rounds/arms.py", "check", *JOBS], capture_output=True, text=True)
    text = (FOLDER / "counted.txt").read_text(encoding="utf-8")
    counted = [x for x in text.splitlines() if x and not x.startswith(("#", "FACT "))]
    assert run.returncode == 2 and run.stdout.splitlines() == counted, run.stdout + run.stderr
    # One line for each judged round says what it lost, and one for the round without a verdict why it has none.
    lost, none = [x for x in counted if x.endswith(f"plain virtax v0.1.21: {LOST}")], [x for x in counted if x.startswith("INCOMPLETE ")]
    judged = sum("connection " in x and "boot id " in x for x in counted)
    later = [x for x in counted if x.startswith("SILENT: ")]
    page = (FOLDER / "README.md").read_text(encoding="utf-8")
    table = [[cell.strip() for cell in x.strip("|").split("|")] for x in page.splitlines() if re.match(r"\| \d+ \|", x)]
    away = [x for x in table if x[2] == "not played"]
    assert [x[0] for x in table] == [str(n + 1) for n in range(len(table))] and len(table) == len(JOBS) + len(away)
    assert {f"job-{x[0]}" for x in table if x not in away} == {x.name for x in JOBS} and all(x[1].startswith("Intel ") for x in away)
    facts = {x["id"].removeprefix("plain-0.1.21-"): (x["value"], x["n"]) for x in (json.loads(x[5:]) for x in text.splitlines() if x.startswith("FACT "))}
    assert facts == {"lost": (len(lost), judged), "silent-later": (len(later), judged), "not-judged": (len(none), len(JOBS)),
                     "not-played": (len(away), len(table))}
    assert judged + len(none) == len(JOBS)
    said = {x[0]: x for x in table}
    for job in JOBS:
        meta, row = json.loads((job / "meta.json").read_text()), said[job.name[-1]]
        assert meta["virtax"] == "vx 0.1.21, built from defc4b89c7bf02fb8206424f1e828d8444fabe9f." and "ours" not in meta and meta["planted"] == 1
        assert meta["processor"].startswith(row[1] + " ")
        if "no verdict" not in row[2]:
            back = [json.loads(x) for x in (job / "after.jsonl").read_text().splitlines()]
            seconds = ([x["ns"] for x in back if "answer" in x][-1] - meta["crash_ns"]) / 1e9
            assert row[4].startswith(f"{seconds:.1f} s after the crash"), job
