"""Did the crash meet a request? The caller has to ask on until the machine is back: whoever stops at the
first sign of a crash finds the same guest afterwards and says nothing about what was on its way."""
from pathlib import Path
import shutil

import pytest

from conftest import change, play, recount, renew
import judge
from record import rows

RECORDED = Path(__file__).with_name("recorded")


@pytest.fixture
def recorded(tmp_path, replay):
    """A real round of form 4. Today's judges name its form. With what form 5 wants added, they say what
    they say about the crash."""
    def ask(name):
        raw = shutil.copytree(RECORDED / name, tmp_path / name)
        before = replay(raw, all=True)
        assert (before["verdict"], before["reasons"]) == ("INCOMPLETE", ["recorded_before_form_5"])
        renew(raw)
        said = replay(raw, all=True)
        assert all(before[k] == said[k] for k in ("waited_ms", "silence_ms", "met_by", "confirmed", "on_disk"))
        return said
    return ask


def test_a_real_crash_that_met_no_request(recorded):
    """Recorded on a test server. It still answered for 0.1 s after the line of its panic, the caller
    took that for the last answer, and for 13 s no request was on its way. All was well afterwards."""
    said = recorded("crash-met-nothing")
    assert (said["verdict"], said["reasons"]) == ("INCOMPLETE", ["no_request_met_the_crash"])
    assert said["waited_ms"] is said["silence_ms"] is said["met_by"] is None


@pytest.mark.parametrize("name,sent,answered,silence", [
    ("crash-met-request-1", 3910, 8567, 4680), ("crash-met-request-2", 3336, 7838, 4502)])
def test_a_real_crash_that_met_a_request(recorded, name, sent, answered, silence):
    """The same caller with more luck: the last request before the stop was answered after it. That it
    paused later, before the next Linux was seen, takes nothing from that."""
    said = recorded(name)
    assert (said["verdict"], said["reasons"]) == ("PASS", ["crash_survived"])
    assert (said["waited_ms"], said["silence_ms"]) == (answered - sent, silence)
    assert said["met_by"] == "request"


@pytest.fixture(scope="module", params=["1-panic", "2-panic"], ids=["caller first", "guest first"])
def lingering(request, tmp_path_factory):
    """The same server, played: it answers after its last line, the guest goes on, and only then can the
    second Linux be asked."""
    made = tmp_path_factory.getbasetemp() / "lingering"
    if not made.exists():
        made.mkdir()
        play(made, 2, "panic", away=2, takeover=True, lingers=0.001, boots=4)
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
    panic, back = steps["panic"]["data"], steps["kernel_changed"]["t_ms"]
    # When the server let the machine go on, by the clock of the round.
    on, = map(int, (lingering.parents[1] / f"server-{lingering.name}" / "went-on").read_text().split())
    on = panic["asked_ms"] + (on - panic["asked_ns"]) // 10**6
    assert any(panic["seen_ms"] < a["t_ms"] < on for a in answers)  # The old Linux still ran after its last line.
    n = longest(asked, answers)
    assert asked[n]["t_ms"] < on <= answers[n]["t_ms"]  # On its way while the machine stood still.
    assert answers[n-1]["t_ms"] < on
    assert said["waited_ms"] == answers[n]["t_ms"] - asked[n]["t_ms"]
    assert said["silence_ms"] == answers[n]["t_ms"] - answers[n-1]["t_ms"]
    ended = steps["traffic_stopped"]["t_ms"]
    assert any(back <= m["t_ms"] and a["t_ms"] <= ended for m, a in zip(asked, answers))
    row, = [r for r in rows(lingering.parent / "rounds.jsonl") if f"{r['round']}-{r['case']}" == lingering.name]
    assert (row["silence_ms"], row["met_by"], row["hits"]) == (said["silence_ms"], said["met_by"], 1)


def test_a_slow_answer_of_the_next_linux_is_not_the_crash(lingering, tmp_path, replay):
    raw = shutil.copytree(lingering, tmp_path / "raw")
    asked, answers, steps = times(raw)
    n = next(i for i, m in enumerate(asked) if m["t_ms"] >= steps["kernel_changed"]["t_ms"])
    sent = asked[n]["t_ms"]
    assert n < len(answers)

    def later(lines):
        for row in lines:
            if row["t_ms"] > sent or row is not lines[0] and row.get("count") == n + 1 and "clock" in row:
                row["t_ms"] += 15_000
    for name in ("caller.jsonl", "guest.jsonl", "tcp.jsonl", "events.jsonl"):
        change(raw, name, later)
    found, before = replay(raw, all=True), replay(lingering, all=True)
    assert found["verdict"] == "PASS"
    assert [found[k] for k in ("waited_ms", "silence_ms", "met_by")] == [before[k] for k in ("waited_ms", "silence_ms", "met_by")]


def test_what_the_crash_met(lingering, tmp_path, replay):
    """A request of the caller, or a line of the guest while nothing of the caller was under way."""
    raw = shutil.copytree(lingering, tmp_path / "raw")
    asked, answers, _ = times(raw)
    op = asked[longest(asked, answers)]["op"]
    assert replay(raw, all=True)["met_by"] == ("guest_line" if op == "pulse" else "request")
    # The same with the long wait at the number before it, which is of the other kind in one of the rounds.
    n = longest(asked, answers)
    wait = answers[n]["t_ms"] - asked[n]["t_ms"]
    change(raw, "guest.jsonl", lambda lines: lines[n-1].update(t_ms=lines[n-1]["t_ms"] + wait - 30))
    change(raw, "caller.jsonl", lambda lines: lines[n].update(t_ms=lines[n]["t_ms"] + wait - 30))
    recount(raw)
    said = replay(raw, all=True)
    assert said["verdict"] == "PASS"
    assert said["met_by"] == ("guest_line" if asked[n-1]["op"] == "pulse" else "request")


def test_the_second_longest_wait(lingering, tmp_path, replay):
    """Did the machine run on at once, or did it stop once more? That is told beside the wait that met the
    crash, with its time, and changes no verdict."""
    raw = shutil.copytree(lingering, tmp_path / "raw")
    asked, answers, steps = times(raw)
    ordered, met = steps["panic"]["data"]["asked_ms"], longest(asked, answers)
    waits = {n: a["t_ms"] - m["t_ms"] for n, (m, a) in enumerate(zip(asked, answers))
             if n != met and a["t_ms"] > ordered}
    said = replay(raw, all=True)
    assert said["next_wait_ms"] == max(waits.values()) < said["waited_ms"]
    for n in (met + 1, met + 2):  # One is a request, the other a line of the guest.
        again, begin = shutil.copytree(lingering, tmp_path / str(n)), answers[n]["t_ms"]

        def later(lines):
            for row in lines:
                after = row["t_ms"] > begin if "step" in row else row["count"] > n + ("expected_proof" in row)
                row["t_ms"] += 900 * after
        for name in ("caller.jsonl", "guest.jsonl", "events.jsonl"):
            change(again, name, later)
        recount(again)
        said = replay(again, all=True)
        assert (said["verdict"], said["next_wait_ms"]) == ("PASS", waits[n] + 900)
        assert said["next_wait_at_ms"] == asked[n]["t_ms"] - ordered
        assert said["next_wait_by"] == ("guest_line" if asked[n]["op"] == "pulse" else "request")


def test_no_wait_without_a_crash(played, replay):
    said = replay(played / "1-live", all=True)
    assert said["next_wait_ms"] is said["next_wait_at_ms"] is said["next_wait_by"] is None


@pytest.mark.parametrize("rest,answer", [(400, "PASS"), (600, "INCOMPLETE")])
def test_a_pause_of_the_caller(lingering, tmp_path, replay, rest, answer):
    """Between the order to crash and the long wait: the stop could hide in it."""
    raw = shutil.copytree(lingering, tmp_path / "raw")
    asked, answers, steps = times(raw)
    n = next(i for i, m in enumerate(asked) if m["t_ms"] > steps["panic"]["data"]["asked_ms"])
    begin = answers[n-1]["t_ms"]
    move = begin + rest - asked[n]["t_ms"]
    def later(lines):
        for row in lines:
            if row["count"] > n if "step" not in row else row["t_ms"] > begin:
                row["t_ms"] += move
    for name in ("caller.jsonl", "guest.jsonl", "events.jsonl"):
        change(raw, name, later)
    recount(raw)
    change(raw, "events.jsonl", lambda lines: [
        e["data"].update(seen_ms=e["data"]["seen_ms"] + move) for e in lines if e["step"] == "panic"])
    assert replay(raw)[0] == answer
    if answer != "PASS":
        assert replay(raw)[1] == "no_request_met_the_crash"


def test_a_long_wait_before_the_last_line(lingering, tmp_path, replay):
    """A slow answer of the old Linux is not the crash. The pause after it could hide that."""
    raw = shutil.copytree(lingering, tmp_path / "raw")
    asked, answers, _ = times(raw)
    n = longest(asked, answers)
    def line(t):
        change(raw, "events.jsonl", lambda lines: [
            e["data"].update(seen_ms=t) for e in lines if e["step"] == "panic"])
    # The new caller knocks after that line, so the time of its answer goes with it.
    change(raw, "events.jsonl", lambda lines: [
        e.update(t_ms=answers[n+2]["t_ms"] + 700) for e in lines if e["step"] in ("panic", "new_connection")])
    def later(lines):
        for row in lines:
            if row["count"] > n + 2 if "step" not in row else row["t_ms"] > answers[n+1]["t_ms"]:
                row["t_ms"] += 700
    for name in ("caller.jsonl", "guest.jsonl", "events.jsonl"):
        change(raw, name, later)
    recount(raw)
    line(answers[n]["t_ms"] - 1)
    assert replay(raw) == ("PASS", "crash_survived")
    line(answers[n]["t_ms"] + 1)
    assert replay(raw) == ("INCOMPLETE", "no_request_met_the_crash")


def test_a_request_that_did_not_wait(lingering, tmp_path, replay):
    """It was sent when the machine was back. Whether the silence before it held a crash cannot be told."""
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
        assert r.silence >= r.waited > 5000
