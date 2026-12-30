"""The list of the runs in which three servers crash one after the other."""
from collections import Counter

from cluster_crash import planned
import spread


def test_the_list_has_each_order_and_each_pair_of_pauses():
    rounds = list(spread.plan(7))
    assert len(rounds) == spread.ROUNDS == 30
    assert list(Counter(tuple(times) for times, _ in rounds).values()) == [5] * 6
    assert Counter(worker for _, worker in rounds) == {"worker-2": 15, "worker-3": 15}
    pairs = Counter()
    for times, _ in rounds:
        first, second, third = times.values()
        assert first == 0 and third <= 60
        pairs[tuple(next(i for i, (low, high) in enumerate(spread.PAUSES) if low <= round(pause, 1) <= high)
                    for pause in (second, third - second))] += 1
    assert pairs.pop((0, 0)) == 6 and len(pairs) == 8 and set(pairs.values()) == {3}


def test_a_seed_gives_its_list_and_another_one_another():
    assert list(spread.lines(7)) == list(spread.lines(7)) != list(spread.lines(8))


def test_the_driver_takes_each_line():
    for (times, worker), line in zip(spread.plan(7), spread.lines(7), strict=True):
        name, kind, _, release, *words = line.split()
        assert name.startswith("run-") and (kind, release) == ("ours", "release")
        assert planned(words[words.index("--spread") + 1].split(",")) == times and words[-1] == worker
