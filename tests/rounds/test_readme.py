"""What README.md shows of the real server is what the raw files say."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_the_real_server_went_on_and_the_controls_did_not():
    def rows(name):
        text = (ROOT / "results" / name / "again.txt").read_text(encoding="utf-8")
        return [line.split()[:4] for line in text.splitlines() if re.match(r"[rc]-\S+ +(PASS|FAIL) ", line)]

    assert rows("rented-1") == [[f"r-{n}", "PASS", "PASS", "yes"] for n in (1, 2, 3)]
    assert sorted(rows("rented-controls-1")) == [[name, "FAIL", "FAIL", "no"] for name in ("c-makers", "c-no-capture", "c-no-disk")]
