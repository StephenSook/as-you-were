"""What behind.py reads from a server, without one."""
from contextlib import nullcontext
import json

import pytest

import behind


def test_the_worker_is_read_by_names(monkeypatch):
    """systemd prints what it is asked for in an order of its own."""
    lines = ["ExecMainStartTimestampMonotonic=5250000", "ActiveState=active"]
    for unit in (lines, lines[::-1]):
        said = "\n".join([*unit, "9.50 30.00", "boot-1"])
        monkeypatch.setattr(behind.HIT, "call", lambda *asked, **limits: said, raising=False)
        assert behind.worker() == dict(active=True, since=5.25, now=9.5, boot="boot-1")


def test_a_worker_that_only_starts_is_not_active(monkeypatch):
    monkeypatch.setattr(behind.HIT, "call", lambda *asked, **limits:
                        "ActiveState=activating\nExecMainStartTimestampMonotonic=0\n1.00 1.00\nboot-2", raising=False)
    assert behind.worker()["active"] is False


def test_both_kinds_come_in_turn():
    assert behind.in_turn(2, 2) == ["crash", "held"] * 2
    assert behind.in_turn(3, 1) == ["crash", "held", "crash", "crash"]
    assert behind.in_turn(0, 1) == ["held"]


def test_a_server_that_is_away_has_no_answer_yet():
    said = iter([RuntimeError("away"), None, "here"])

    def probe():
        one = next(said)
        if isinstance(one, Exception):
            raise one
        return one

    assert behind.until(probe, 5) == "here"
    assert behind.until(lambda: None, .3) is None


def test_no_round_has_the_time_limit_of_an_earlier_one(monkeypatch, tmp_path):
    seen = []

    def once(root, n, kind, machine, owner):
        seen.append(machine.deadline)
        machine.deadline = 1  # As the clean-up of its session leaves it.

    monkeypatch.setattr(behind, "once", once)
    for name in ("locked_server", "session", "searched_after"):  # test_searched_runs.py is about the last one.
        monkeypatch.setattr(behind, name, lambda _: nullcontext())
    monkeypatch.setattr(behind.Machine, "vx", lambda self, *words: "vx played")
    monkeypatch.setattr("sys.argv", ["behind.py", str(tmp_path / "new"), "--crash", "2", "--held", "1"])
    behind.main()
    assert seen == [None] * 3


def test_the_numbers_of_a_run(tmp_path):
    """A time that never came is counted as one that did not follow, and is in no middle value."""
    folder = tmp_path / "chain"
    folder.mkdir()
    rows = [("crash", 2.5), ("held", None), ("crash", 3.5), ("held", 4.25), ("held", None)]
    (folder / "behind.jsonl").write_text("".join(json.dumps(dict(kind=k, follows_s=t)) + "\n" for k, t in rows))
    with pytest.raises(ValueError, match="the search for keys of its servers says nothing"):
        behind.facts(folder, "c" * 40)
    (folder / "key-scan.json").write_text('{"key_scan": "checked"}')
    behind.facts(folder, "c" * 40)
    found = [json.loads(line.removeprefix("FACT ")) for line in (folder / "facts.txt").read_text().splitlines()]
    assert {f["id"]: (f["value"], f["n"], f["worst"]) for f in found} == {
        "chain-crash-followed": (2, 2, None), "chain-crash-follows-s": (3.0, 2, 3.5),
        "chain-held-followed": (1, 3, None), "chain-held-follows-s": (4.2, 1, 4.2)}
