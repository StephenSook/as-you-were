"""What README.md shows of the real server is what the raw files say."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def rows(name):
    text = (ROOT / "results" / name / "again.txt").read_text(encoding="utf-8")
    return [line.split()[:4] for line in text.splitlines() if re.match(r"[bcder]-\S+ +(PASS|FAIL) ", line)]


def test_the_real_server_went_on_and_the_controls_did_not():
    assert rows("rented-1") == [[f"r-{n}", "PASS", "PASS", "yes"] for n in (1, 2, 3)]
    assert sorted(rows("rented-controls-1")) == [[name, "FAIL", "FAIL", "no"] for name in ("c-makers", "c-no-capture", "c-no-disk")]
    assert rows("rented-2") == [[f"b-{n}", "PASS", "PASS", "yes"] for n in (1, 2, 3)]
    controls = ("d-makers-1", "d-makers-2", "d-makers-3", "d-no-capture", "d-no-disk")
    assert sorted(rows("rented-controls-2")) == [[name, "FAIL", "FAIL", "no"] for name in controls]


def test_the_real_server_went_on_with_the_build_that_is_handed_in():
    assert rows("rented-3") == [[f"e-{n}", "PASS", "PASS", "yes"] for n in (1, 2, 3)]
