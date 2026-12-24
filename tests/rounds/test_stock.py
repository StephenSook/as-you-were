import json
from pathlib import Path

import pytest

import stock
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


class Reached(Exception):
    """The test has seen what it wanted."""


def test_no_client_ends_itself_before_the_round():
    """Else a slow comeback looks like a connection that the crash broke."""
    from session import ROUND
    asked = []

    class Client:
        def __init__(self, stack, args):
            asked.append(args)

        def ask(self, *_):
            raise Reached

    class Database:
        redis = ("localhost", "1")

        def command(self, tool):
            return [tool]

    with pytest.MonkeyPatch.context() as patch, pytest.raises(Reached):
        patch.setattr(stock, "Stream", Client)
        stock.before(Database(), None, None, "x")
    curl, = [args for args in asked if args[0] == "curl"]
    assert "--max-time" not in curl or float(curl[curl.index("--max-time") + 1]) > ROUND


@pytest.mark.parametrize("found,verdict", [
    (dict(curl=0, redis_session=False, postgres_session=False, transaction=False), "FAIL"),
    (dict(curl=2, redis_session=True, postgres_session=True, transaction=True), "INCOMPLETE")])
def test_a_later_look_that_breaks_off(tmp_path, monkeypatch, found, verdict):
    """The sessions were asked before it. What they showed stays, and a look that is missing is no
    failure."""
    def after(db, streams, name, readings):
        readings.update(found)
        raise TimeoutError("the database does not come")

    class Server:
        def call(self, *_, **__):
            return "0"

        def scan(self, *_):
            return "checked"

    def before(db, stack, path, name):
        path.write_text(what)

    for name, fake in dict(before=before, run_trial=lambda *_: None, after=after,
                           observed=lambda *_: True, judge=lambda _: "FAIL").items():
        monkeypatch.setattr(stock, name, fake)
    key = tmp_path / "key"
    key.write_text("7" * 64 + "\n")
    for what, keys, secret in (("nothing", [key], "checked"), ("a line with " + "7" * 64, [key], "FOUND"),
                               ("nothing", [], "unchecked")):
        out = tmp_path / secret
        with pytest.raises(TimeoutError):
            stock.exercise(Server(), None, None, out, dict(case="panic", expected="FAIL"), keys)
        said = json.loads((out / "clients.json").read_text())
        assert (said["clients"], said["key_scan"]) == (verdict, secret)
        assert said["verdict"] == (verdict if secret == "checked" else "INCOMPLETE")


def test_stock_receipts():
    from judge import judge, read, totals
    from run import observed
    from stock import IMAGES, N

    root = Path(__file__).resolve().parents[2] / "results/stock-plain"
    reports, ok = read(root / "rounds.jsonl")
    assert ok and sorted(r["case"] for r in reports) == ["live", "panic"]  # The seed gives the order.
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
        assert report["scan"] == report["key_scan"] == "checked"
        assert assess(report["readings"], N) == report["clients"] == report["verdict"] == trial["expected"]
