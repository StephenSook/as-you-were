import json
from pathlib import Path

import pytest

import bench


def test_complete_table():
    plan = list(bench.plan())
    assert set(bench.RULES["arms"]) == {"stock", "sync", "keep", "strict", "no_hold"}
    assert len({p["row"] for p in plan}) == 5
    for arm in bench.RULES["control"]:
        for name in bench.RULES["rows"]:
            subset = [r for r in plan if r["row"] == name and r["arm"] == arm]
            assert len([r for r in subset if r["phase"] == "warm"]) >= 5
            assert {p["phase"] for p in subset} == {"warmup", "warm"}
    assert bench.validate(plan)
    assert not bench.validate(plan[1:])
    assert not bench.validate([p for p in plan if p["arm"] != "stock"])
    assert not bench.validate(plan + [plan[0]])


def test_pairs_reverse_in_replication():
    rows = list(bench.plan(replica=True))
    assert bench.validate(rows, replica=True)
    assert not bench.validate(rows[:-2], replica=True)
    for row in bench.RULES["rows"]:
        pairs = [p for p in rows if p["row"] == row and p["repeat"] == 1]
        assert len(pairs) == 2 * bench.REPLICA["batches"][row]
        assert [p["arm"] for p in pairs[:4]] == ["stock", "stock_repeat", "stock_repeat", "stock"]
        assert bench.spec(pairs[0])["count"] == bench.REPLICA["per_batch"][row]


def test_worst_and_failed_attempt():
    late = dict(phase="warm", elapsed_ns=100000, samples=[1, 11, 7, 9], verdict="PASS")
    failed = dict(phase="warm", verdict="FAIL")
    invalid = dict(phase="warm", verdict="INVALID")
    warmup = dict(late, phase="warmup", samples=[100])
    summary = bench.summarize([late, failed, invalid, warmup])
    assert summary["attempts"] == 4
    assert summary["worst_ns"] == 11 and summary["p99_ns"] == 11
    assert summary["median_ns"] == 8
    assert summary["counts"]["INVALID"] == summary["counts"]["FAIL"] == 1
    assert summary["samples"] == 4
    assert bench.summarize([failed])["worst_ns"] is None


def test_control_files(tmp_path):
    root = Path(__file__).resolve().parents[2] / "results/bench-plain"
    assert bench.render(root, verify=True)
    assert bench.render(root.with_name("bench-paired"), verify=True)
    for name in ("raw.jsonl", "meta.json"):
        (tmp_path / name).write_bytes((root / name).read_bytes())
    broken = (root / "raw.jsonl").read_bytes().splitlines(keepends=True)
    (tmp_path / "raw.jsonl").write_bytes(b"".join(broken[:-1]))
    with pytest.raises(ValueError, match="missing"):
        bench.render(tmp_path)
    replica = json.loads((bench.HERE / "bench-replica.json").read_bytes())
    for row, spec in bench.RULES["rows"].items():
        assert replica["batches"][row] % 2 == 0
        assert replica["per_batch"][row] * replica["batches"][row] >= spec["count"]
