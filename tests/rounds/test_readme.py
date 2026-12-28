"""What README.md shows of the real server is what the raw files say."""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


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
