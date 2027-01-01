"""The rounds with virtax alone, of newer releases than the one that our build is made from: their raw files are counted again, and
the page and the facts of each say that."""
import json
from pathlib import Path
import re
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parent.parent.parent
LOST = re.compile(r"plain virtax v(\S+): connection (reset|silent), boot id different, value gone")


# The commit of each release, and what ./try check ends with: 2 after a round without a verdict, 1 after one that was silent later, else 0.
@pytest.mark.parametrize("release, commit, ends", [("0.1.21", "defc4b89c7bf02fb8206424f1e828d8444fabe9f", 2),
                                                   ("0.1.24", "f7e1cdbd367136525934cd8ce0f84f4637a5a61b", 1),
                                                   ("0.1.29", "9b72aa87b587c453deee2bed14985a1e7dbb6124", 0),
                                                   ("0.1.30", "ffa62d95155b3dc170f036f0379750c07e4de904", 0)])
def test_the_rounds_of_a_newer_release_say_what_stands_beside_them(release, commit, ends):
    folder = ROOT / f"results/github-plain-{release}"
    jobs = sorted(folder.glob("job-?"))
    run = subprocess.run([sys.executable, "-I", ROOT / "tests/rounds/arms.py", "check", *jobs], capture_output=True, text=True)
    text = (folder / "counted.txt").read_text(encoding="utf-8")
    counted = [x for x in text.splitlines() if x and not x.startswith(("#", "FACT "))]
    assert run.returncode == ends and run.stdout.splitlines() == counted, run.stdout + run.stderr
    # One line for each judged round says what it lost, and one for each round without a verdict why it has none.
    lost, none = [x for x in map(LOST.search, counted) if x and x[1] == release], [x for x in counted if x.startswith("INCOMPLETE ")]
    judged = sum("connection " in x and "boot id " in x for x in counted)
    later = [x for x in counted if x.startswith("SILENT: ")]
    page = (folder / "README.md").read_text(encoding="utf-8")
    table = [[cell.strip() for cell in x.strip("|").split("|")] for x in page.splitlines() if re.match(r"\| \d+ \|", x)]
    away = [x for x in table if x[2] == "not played"]
    assert [x[0] for x in table] == [str(n + 1) for n in range(len(table))] and len(table) == len(jobs) + len(away)
    assert {f"job-{x[0]}" for x in table if x not in away} == {x.name for x in jobs} and all(x[1].startswith("Intel ") for x in away)
    facts = {x["id"].removeprefix(f"plain-{release}-"): (x["value"], x["n"]) for x in (json.loads(x[5:]) for x in text.splitlines() if x.startswith("FACT "))}
    assert facts == {"lost": (len(lost), judged), "silent-later": (len(later), judged), "not-judged": (len(none), len(jobs)),
                     "not-played": (len(away), len(table))}
    assert judged + len(none) == len(jobs)
    said = {x[0]: x for x in table}
    ways = iter(x[2] for x in lost)
    for job in jobs:
        meta, row = json.loads((job / "meta.json").read_text()), said[job.name[-1]]
        assert meta["virtax"] == f"vx {release}, built from {commit}." and "ours" not in meta and meta["planted"] == 1
        assert meta["processor"].startswith(row[1] + " ")
        if "no verdict" not in row[2]:
            back = [json.loads(x) for x in (job / "after.jsonl").read_text().splitlines()]
            seconds = ([x["ns"] for x in back if "answer" in x][-1] - meta["crash_ns"]) / 1e9
            assert row[4].startswith(f"{seconds:.1f} s after the crash"), job
            assert row[3] == f"{next(ways)}, started anew, gone", job
