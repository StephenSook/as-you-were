"""Check a real transcript, then damage it and sign the changed bytes again."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest

import record

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "results/witness-checks"


@pytest.fixture(scope="session")
def checker(tmp_path_factory):
    target = tmp_path_factory.mktemp("go") / "recheck"
    subprocess.run(["go", "build", "-o", target, ROOT / "tests/rounds/recheck.go"],
                   check=True, timeout=90)
    return target


def test_tamper(tmp_path, checker):
    run = tmp_path / "run-live"
    record.pack(RAW / "1-live", run, checker)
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


def test_stale_pulse(tmp_path, checker):
    run = tmp_path / "run-live"
    record.pack(RAW / "2-live", run, checker)
    for name in ("caller.jsonl", "guest.jsonl", "witness.jsonl"):
        rows = [json.loads(s) for s in (run / name).read_text().splitlines()]
        for row in rows[2:]:
            row["t_ms"] += 3000
        (run / name).write_bytes(b"".join(map(record.line, rows)))
    record.seal(run)
    assert record.check(run, checker) == ("INCOMPLETE", "INCOMPLETE")


def test_negative(tmp_path, checker):
    run = tmp_path / "run-plain"
    record.pack(RAW / "2-panic", run, checker)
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
    assert plain["must_fail"] and plain["value"] == 0 and plain["n"] == 4
    (root / RAW.name / "1-panic/guest.jsonl").unlink()
    with pytest.raises((ValueError, OSError)):
        record.facts(root, checker)
    assert old == output.read_bytes()


def test_saved_control(tmp_path, checker):
    run = tmp_path / "run-plain"
    record.pack(RAW / "1-panic", run, checker)
    sample = ROOT / "tests/rounds/sample/run-plain"
    assert record.check(sample, checker) == ("FAIL", "FAIL")
    assert record.sums(run) == record.sums(sample)


def test_counts():
    rows = [{"t_ms": n, "count": i+1} for i, n in enumerate([0, 99, 100, 300, 311])]
    assert record.samples(rows, 311) == [(0, 2), (100, 3), (200, None), (300, 4)]
