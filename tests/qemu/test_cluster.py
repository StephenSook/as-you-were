"""Boundary of the one-second guarantee. These are inputs to the clock check."""
import pytest

from cluster_crash import bound


def test_panic_window():
    rows = [dict(server=i, asked_ns=str(i), panic_seen_ns=i+1) for i in (1, 2, 3)]
    rows[-1]["panic_seen_ns"] = 1_000_000_000
    assert bound(rows) == 999_999_999
    rows[-1]["panic_seen_ns"] += 1
    assert bound(rows) == 1_000_000_000
    rows[-1]["panic_seen_ns"] += 1
    with pytest.raises(ValueError):
        bound(rows)
    with pytest.raises(ValueError):
        bound(rows[:-1])
