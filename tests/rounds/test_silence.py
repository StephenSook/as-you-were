"""Did the crash meet a request? The caller has to ask on until the machine is back: whoever stops at the
first sign of a crash finds the same guest afterwards and says nothing about what was on its way."""
from pathlib import Path
import shutil

import pytest

from conftest import change, play
import judge
from record import rows

RECORDED = Path(__file__).with_name("recorded")


@pytest.mark.parametrize("name,silence", [
    ("quiet-crash-1", 17307 - 3335), ("quiet-crash-2", 14204 - 8888), ("quiet-crash-3", 15664 - 8189)])
def test_a_real_round_in_which_nobody_asked(replay, name, silence):
    """Recorded on a test server, with everything well afterwards. In the first one the server still
    answered for 0.1 s after the line of its panic, the caller took that for its last answer, and for
    13 s no request was on its way. In the others one request waited for more than 4 s, and then nobody
    asked for more than 5 s, before the next Linux was seen: the files do not say which was the crash."""
    said = replay(RECORDED / name, all=True)
    assert (said["verdict"], said["reasons"]) == ("INCOMPLETE", ["no_request_met_the_crash"])
    assert said["silence_ms"] == silence


@pytest.fixture(scope="module", params=["1-panic", "2-panic"], ids=["caller first", "guest first"])
def lingering(request, tmp_path_factory):
    """The same server, played: it answers after its last line, the guest goes on, and only then can the
    second Linux be asked."""
    made = tmp_path_factory.getbasetemp() / "lingering"
    if not made.exists():
        made.mkdir()
        play(made, 2, "panic", away=2, takeover=True, lingers=0.2, boots=4)
    return made / "rounds" / request.param


def times(raw):
    asked, answers = rows(raw / "caller.jsonl"), rows(raw / "guest.jsonl")
    steps = {e["step"]: e for e in rows(raw / "events.jsonl")}
    return asked, answers, steps


def longest(asked, answers):
    return max(range(4, len(answers)), key=lambda n: answers[n]["t_ms"] - asked[n]["t_ms"])


def test_the_numbers_go_on_until_the_machine_is_back(lingering, replay):
    said = replay(lingering, all=True)
    assert (said["verdict"], said["reasons"]) == ("PASS", ["crash_survived"])
    asked, answers, steps = times(lingering)
    seen, back = steps["panic"]["data"]["seen_ms"], steps["kernel_changed"]["t_ms"]
    assert any(seen < a["t_ms"] < seen + 1000 for a in answers)  # The old Linux still ran.
    n = longest(asked, answers)
    assert asked[n]["t_ms"] - answers[n-1]["t_ms"] < 100  # Sent before the machine stood still,
    assert 1700 < answers[n]["t_ms"] - asked[n]["t_ms"]  # and answered when it went on.
    assert said["silence_ms"] == answers[n]["t_ms"] - answers[n-1]["t_ms"] < 4000
    ended = steps["traffic_stopped"]["t_ms"]
    assert any(back <= m["t_ms"] and a["t_ms"] <= ended for m, a in zip(asked, answers))
    row, = [r for r in rows(lingering.parent / "rounds.jsonl") if f"{r['round']}-{r['case']}" == lingering.name]
    assert (row["silence_ms"], row["hits"]) == (said["silence_ms"], 1)


@pytest.mark.parametrize("rest,answer", [(400, "PASS"), (600, "INCOMPLETE")])
def test_a_pause_of_the_caller(lingering, tmp_path, replay, rest, answer):
    """Anywhere between the order to crash and the end: a crash could hide in it."""
    raw = shutil.copytree(lingering, tmp_path / "raw")
    asked, answers, steps = times(raw)
    n = next(i for i, m in enumerate(asked) if m["t_ms"] > steps["panic"]["data"]["asked_ms"])
    begin = answers[n-1]["t_ms"]
    move = begin + rest - asked[n]["t_ms"]
    def later(lines):
        for row in lines:
            if row["t_ms"] > begin or row.get("count") == n + 1:
                row["t_ms"] += move
    for name in ("caller.jsonl", "guest.jsonl", "events.jsonl"):
        change(raw, name, later)
    change(raw, "events.jsonl", lambda lines: [
        e["data"].update(seen_ms=e["data"]["seen_ms"] + move) for e in lines if e["step"] == "panic"])
    assert replay(raw)[0] == answer
    if answer != "PASS":
        assert replay(raw)[1] == "no_request_met_the_crash"


def test_a_request_that_did_not_wait(lingering, tmp_path, replay):
    """It was sent when the machine was back. Whether the silence before it held a crash, nobody knows."""
    raw = shutil.copytree(lingering, tmp_path / "raw")
    asked, answers, _ = times(raw)
    n = longest(asked, answers)
    change(raw, "caller.jsonl", lambda lines: lines[n].update(t_ms=answers[n]["t_ms"] - 20))
    assert replay(raw) == ("INCOMPLETE", "no_request_met_the_crash")


def test_the_last_line_is_not_the_end(lingering, tmp_path, replay):
    """Only what was asked after the second Linux was there was answered by it."""
    raw = shutil.copytree(lingering, tmp_path / "raw")
    last = rows(raw / "guest.jsonl")[-1]["t_ms"]
    def late(lines):
        for row in lines:
            if row["step"] in ("second_linux", "kernel_changed", "traffic_stopped"):
                row["t_ms"] = last
    change(raw, "events.jsonl", late)
    assert replay(raw)[1] == "no_reply_after_crash"


def test_the_recorded_plain_rounds_had_a_request_on_its_way():
    """Their silences are whole: the last request was sent at once and waited until its connection ended."""
    folders = sorted((Path(__file__).parents[2] / "results/witness-checks").glob("*-panic"))
    assert len(folders) >= 3
    for raw in folders:
        r = judge.Round(raw)
        judge.requests(r)
        assert r.silence > 5000
