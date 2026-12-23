import json
from pathlib import Path

import pytest

from stock import assess


@pytest.mark.parametrize("field", ["redis", "postgres", "pgbench", "redis_benchmark", "curl",
                                   "transaction", "redis_session", "postgres_session"])
def test_lost_confirmation_or_session(field):
    values = dict(redis=[1, 2], postgres=[1, 2], pgbench=[1, 2], redis_benchmark=2,
                  curl=2, transaction=True, redis_session=True, postgres_session=True)
    assert assess(values, 2) == "PASS"
    partial = values.copy()
    del partial[field]
    assert assess(partial, 2) == "INCOMPLETE"
    partial[field] = [1] if isinstance(values[field], list) else 0
    assert assess(partial, 2) == "FAIL"


def test_confirmations_must_be_ordered():
    assert assess({"postgres": [2, 1]}, 2) == "FAIL"
    assert assess({"redis": [1, 1]}, 2) == "FAIL"
    assert assess({}, 0) != "PASS"


def test_stock_receipts():
    from judge import judge, read, totals
    from run import observed
    from stock import IMAGES, N

    root = Path(__file__).resolve().parents[2] / "results/stock-plain"
    reports, ok = read(root / "rounds.jsonl")
    assert ok and [r["case"] for r in reports] == ["live", "panic"]
    assert json.loads((root / "images.json").read_text()) == IMAGES
    assert totals(r["verdict"] for r in reports) == json.loads((root / "totals.json").read_text())
    for report in reports:
        path = root / report["case"]
        assert json.loads((path / "clients.json").read_text()) == report
        receipts, ok = read(path / "receipts.jsonl")
        assert ok and len(receipts) == 2*N+3
        assert all(a["t_ns"] < b["t_ns"] for a, b in zip(receipts, receipts[1:]))
        for tool in ("psql", "redis-cli"):
            assert [r["confirmed"] for r in receipts[:-3] if r["client"] == tool] == list(range(1, N+1))
        assert receipts[-3]["client"] == "redis-benchmark" and receipts[-3]["confirmed_through"] == N
        assert receipts[-2]["client"] == "pgbench" and receipts[-2]["confirmed"] == list(range(1, N+1))
        assert receipts[-1]["curl"] == 1 and receipts[-1]["transaction"]
        raw = path / "witness"
        trial = json.loads((raw / "meta.json").read_text())["trial"]
        assert observed(raw, trial) and judge(raw) == report["witness"] == trial["expected"]
        assert report["scan"] == "checked"
        assert assess(report["readings"], N) == report["clients"] == report["verdict"] == trial["expected"]
