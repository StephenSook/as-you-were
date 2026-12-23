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
