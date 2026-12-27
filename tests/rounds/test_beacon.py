# SPDX-License-Identifier: Apache-2.0
"""The moments of a row of crashes from a public beacon (../chain/beacon.py), without the beacon and without a server."""
import hashlib
import json
from pathlib import Path
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "chain"))
import beacon  # noqa: E402
import chain  # noqa: E402

# Round 24,000,000 as drand gave it out, with the randomness that its older address gives beside the signature.
ROUND = 24_000_000
SIGNATURE = "8424b59471d1704c0510f7588f4a75cb613aeace03e8bfd2771053220f358a4a5e1f4a0050070df648c9487614ae01f6"
RANDOMNESS = "a48645ed8fafef591ca3cb16f5282a394e91aacad5ad8bc45c4633d8eb632d7e"


def test_a_draw_follows_from_the_number_that_the_beacon_gives_out():
    assert hashlib.sha256(bytes.fromhex(SIGNATURE)).hexdigest() == RANDOMNESS
    assert beacon.drawn(SIGNATURE) == (int(RANDOMNESS, 16) % 30, int(RANDOMNESS, 16) // 30 % 4) == (10, 2)
    many = [beacon.drawn(f"{number:096x}") for number in range(5000)]
    assert {pause for pause, _ in many} == set(range(30)) and {processor for _, processor in many} == set(range(4))


@pytest.mark.parametrize("ahead, number", [(-10, 1), (-9.9, 2), (-7, 2), (0, 5), (0.5, 5), (2, 5), (2.001, 6)])
def test_the_round_is_the_first_one_that_is_due_ten_seconds_later(ahead, number):
    assert beacon.named(beacon.GENESIS + ahead) == number


class Clock:
    """A time that passes only when somebody waits."""

    def __init__(self, at):
        self.at, self.waited = at, []

    def __call__(self):
        return self.at

    def sleep(self, seconds):
        self.waited.append(seconds)
        self.at += seconds


def answered(folder, says, at):
    """What `serve` writes when the beacon says these things one after the other."""
    clock, says = Clock(at), iter(says)
    beacon.write(folder / "3.asks", dict(crash=3, round=ROUND))
    asked = []
    beacon.answer(folder, folder / "3.asks", ask=lambda number: (asked.append((number, clock.at)), next(says))[1], clock=clock, sleep=clock.sleep)
    return json.loads((folder / "3.came").read_text()), asked


def test_the_beacon_is_asked_before_the_time_and_then_until_it_answers(tmp_path):
    due = beacon.due(ROUND)
    came, asked = answered(tmp_path, [(425, None), (200, SIGNATURE)], due - 11)
    assert came == dict(round=ROUND, signature=SIGNATURE, before=425, missed=0, came=due)
    assert asked == [(ROUND, due - 11), (ROUND, due)]
    # It is away for a while, and there is no draw until it is back.
    came, asked = answered(tmp_path, [("URLError", None), (425, None), (503, None), ("TimeoutError", None), (200, SIGNATURE)], due - 11)
    assert came == dict(round=ROUND, signature=SIGNATURE, before="URLError", missed=3, came=due + 1.5) and len(asked) == 5


def drawn(folder, at, signature=SIGNATURE, number=None):
    """One draw of the row, with an answer that comes while it waits."""
    clock, looks = Clock(at), []

    def still():
        looks.append(clock.at)
        if len(looks) == 3:
            asks = json.loads((folder / "7.asks").read_text())
            beacon.write(folder / "7.came", dict(round=number or asks["round"], signature=signature, before=425, missed=0, came=asks["due"] + 0.2))
    return beacon.draw(folder, 7, still, clock, clock.sleep), looks


def test_the_row_names_the_round_first_and_looks_after_its_connections_while_it_waits(tmp_path):
    at = beacon.due(ROUND) - 11.25
    (when, its), looks = drawn(tmp_path, at)
    assert when == beacon.due(ROUND) + beacon.GRACE + 10 and len(looks) == 3
    assert its == dict(crash=7, named=at, due=beacon.due(ROUND), pause=10, processor=2, round=ROUND, signature=SIGNATURE, before=425, missed=0, came=beacon.due(ROUND) + 0.2)
    assert beacon.wrong(its) == []


def test_an_answer_for_another_round_is_none(tmp_path):
    with pytest.raises(ValueError, match="and 24000000 was named"):
        drawn(tmp_path, beacon.due(ROUND) - 11.25, number=ROUND + 1)


def test_a_beacon_that_stays_away_ends_the_row(tmp_path):
    """Otherwise whoever holds it back could wait for a better hour."""
    clock = Clock(beacon.due(ROUND) - 11.25)
    with pytest.raises(TimeoutError, match="no answer of the beacon for 600 s after round 24000000 was due"):
        beacon.draw(tmp_path, 7, lambda: None, clock, clock.sleep)
    assert 600 < clock.at - beacon.due(ROUND) < 601


GOOD = dict(crash=1, named=beacon.due(ROUND) - 11.25, due=beacon.due(ROUND), pause=10, processor=2, round=ROUND, signature=SIGNATURE, before=425, missed=0, came=beacon.due(ROUND) + 0.2)


@pytest.mark.parametrize("change, why", [
    ({}, None),
    ({"pause": 11}, "the pause or the processor is another one"),
    ({"processor": 1}, "the pause or the processor is another one"),
    # Somebody who has seen the number names it afterwards, or takes one of several that he has waited for.
    ({"named": beacon.due(ROUND) - 1}, "not the first one that is due 10 s after"),
    ({"named": beacon.due(ROUND) - 20}, "not the first one that is due 10 s after"),
    ({"round": ROUND + 1}, "not the first one that is due 10 s after"),
    ({"before": 200}, "did not say before that the round is not there yet, but 200"),
    ({"came": beacon.due(ROUND) - 0.1}, "older than the round"),
])
def test_a_draw_that_somebody_could_have_picked_is_found(tmp_path, capsys, change, why):
    (tmp_path / "draws.jsonl").write_text(json.dumps(GOOD | change) + "\n")
    assert beacon.check(tmp_path / "draws.jsonl") == (0 if why is None else 1)
    said = capsys.readouterr().out
    assert ("1 draws, 0 wrong" in said) if why is None else (why in said and "1 draws, 1 wrong" in said)


def test_the_count_wants_each_crash_once_and_the_beacons_own_word(tmp_path, capsys):
    path = tmp_path / "draws.jsonl"
    path.write_text("".join(json.dumps(GOOD | {"crash": crash}) + "\n" for crash in (1, 3)))
    assert beacon.check(path) == 1 and "this is crash 3, and 2 is due" in capsys.readouterr().out
    path.write_text(json.dumps(GOOD) + "\n")
    assert beacon.check(path, lambda number: (200, SIGNATURE)) == 0 and "each signature asked for again" in capsys.readouterr().out
    for other in ((200, SIGNATURE[:-1] + "7"), (425, None), ("URLError", None)):
        assert beacon.check(path, lambda number: other) == 1 and "another signature for it" in capsys.readouterr().out
    path.write_text("")
    assert beacon.check(path) == 1


def row(tmp_path, **args):
    its = chain.Row.__new__(chain.Row)
    its.args, its.folder, its.saved = chain.argparse.Namespace(**{"seed": None, "beacon": None, "rounds": 10} | args), tmp_path, []
    its.save = lambda name, one: its.saved.append((name, one))
    its.still = lambda: None
    return its


def test_a_row_takes_its_moments_from_the_beacon_and_writes_each_draw_down(tmp_path, monkeypatch):
    at = time.time() + 20
    monkeypatch.setattr(chain.beacon, "draw", lambda folder, crash, still: (at, GOOD | {"crash": crash}) if folder == tmp_path / "b" else None)
    its = row(tmp_path, beacon=tmp_path / "b")
    due, processor = its.moment(4, chain.now())
    # The row has a clock that nobody sets, and the beacon has the time of day.
    assert abs((due - chain.now()) / 1e9 - 20) < 0.5 and processor == 2
    assert its.saved == [("draws.jsonl", GOOD | {"crash": 4})]


def test_without_a_beacon_the_seed_says_it_as_before(tmp_path):
    its = row(tmp_path, seed=32)
    pause, processor = chain.plan(32, 10)[3]
    assert its.moment(4, 1000) == (1000 + pause * 10**9, processor) and its.saved == []


def hours(tmp_path, monkeypatch, takes, **args):
    """The numbers of the crashes that a row plays when each takes so many seconds."""
    clock, played = [0], []
    monkeypatch.setattr(chain, "now", lambda: clock[0])
    monkeypatch.setattr(chain, "part", lambda *_: {"second": "1", "keeps": ["x"], "worker": "w"})
    monkeypatch.setattr(chain, "tree", lambda: "t")
    its = row(tmp_path, **{"seed": 1, "what": "run", "hours": None} | args)
    its.n, its.meta, its.facts, its.consoles, its.watched, its.machine = "3", {}, {}, {}, [], "m"
    its.caller = chain.argparse.Namespace(own=chain.argparse.Namespace(who=()))
    its.ends, its.status, its.make = lambda n: 0, lambda n: {"lines": [chain.NONE]}, lambda worker: None
    its.look = lambda number: ({"line": "", "boot": "b", "total_kb": 1, "processors": 4}, [], 0)

    def plays(number, due, processor):
        clock[0] += takes * 10**9
        played.append(number)
        return clock[0]
    its.round = plays
    its.run()
    return played


def test_a_row_with_an_end_in_hours_begins_no_crash_after_it(tmp_path, monkeypatch):
    # 0, 40 and 80 minutes after the start of the row, and none at 120.
    assert hours(tmp_path, monkeypatch, 2400, hours=2, rounds=100) == [1, 2, 3]
    assert hours(tmp_path, monkeypatch, 2400, hours=None, rounds=5) == [1, 2, 3, 4, 5]
    assert hours(tmp_path, monkeypatch, 60, hours=2, rounds=4) == [1, 2, 3, 4]
