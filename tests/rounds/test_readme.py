"""What README.md shows of the real server is what the raw files say."""
import json
import re
import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def rows(name):
    text = (ROOT / "results" / name / "again.txt").read_text(encoding="utf-8")
    return [line.split()[:4] for line in text.splitlines() if re.match(r"[bcdehr]-\S+ +(PASS|FAIL) ", line)]


def test_the_real_server_went_on_and_the_controls_did_not():
    assert rows("rented-1") == [[f"r-{n}", "PASS", "PASS", "yes"] for n in (1, 2, 3)]
    assert sorted(rows("rented-controls-1")) == [[name, "FAIL", "FAIL", "no"] for name in ("c-makers", "c-no-capture", "c-no-disk")]
    assert rows("rented-2") == [[f"b-{n}", "PASS", "PASS", "yes"] for n in (1, 2, 3)]
    controls = ("d-makers-1", "d-makers-2", "d-makers-3", "d-no-capture", "d-no-disk")
    assert sorted(rows("rented-controls-2")) == [[name, "FAIL", "FAIL", "no"] for name in controls]


def test_the_real_server_went_on_with_the_release():
    assert rows("rented-3") == [[f"e-{n}", "PASS", "PASS", "yes"] for n in (1, 2, 3)]


def test_the_hundred_crashes_of_the_real_server_are_counted_again():
    folder = ROOT / "results/rented-4"
    assert rows("rented-4") == [[f"h-{n:03}", "PASS", "PASS", "yes"] for n in range(1, 101)]
    again = subprocess.run([sys.executable, "-B", str(folder / "count.py"), str(folder)], capture_output=True, text=True, encoding="utf-8")
    kept = (folder / "counted.txt").read_text(encoding="utf-8")
    assert again.returncode == 0 and again.stdout == kept[:kept.index("FACT ")]


def writes_of_the_hundred(root=ROOT / "results/rented-4"):
    """How many writes the judged machine had confirmed when the line of the panic was seen, and over the whole rounds."""
    early = every = 0
    for number in range(1, 101):
        judged = root / f"h-{number:03}/judged"
        seen, = (e["data"]["seen_ms"] for e in lines(judged / f"{number}-panic/events.jsonl") if e["step"] == "panic")
        said, = (row for row in lines(judged / "rounds.jsonl") if row["case"] == "panic")
        with tarfile.open(root / f"h-{number:03}/raw.tar.xz", "r|xz") as archive:
            answers = next(m for m in archive if m.name == f"judged/{number}-panic/guest.jsonl")
            times = [json.loads(line)["t_ms"] for line in archive.extractfile(answers)]
        assert len(times) == said["confirmed"] == said["on_disk"], number
        early, every = early + sum(t <= seen for t in times), every + len(times)
    return early, every


def test_the_writes_of_the_hundred_crashes_are_counted_up_to_the_panic():
    early, every = writes_of_the_hundred()
    fact = json.loads((ROOT / "results/facts.json").read_text(encoding="utf-8"))["rented-4-confirmed-before-on-disk-metal-de53afe1-de53afe1"]
    assert early == fact["value"] == fact["n"] < every
    # Each text says until when it counts, and the page of the series has the other number too.
    until = "when the panic showed on the server's console"
    for page in ("README.md", "CLAIMS.md", "docs/TESTS.md", "results/rented-4/README.md"):
        text = (ROOT / page).read_text(encoding="utf-8")
        assert [until in line for line in text.splitlines() if f"{early:,}" in line] == [True], page
    assert f"Over the whole rounds it confirmed {every:,}" in text
