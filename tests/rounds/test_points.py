# SPDX-License-Identifier: Apache-2.0
"""The judge of points.py against output that is made up here: a good round, and the same with one thing wrong."""
import argparse
import copy
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import threading
import time
import zlib

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import points  # noqa: E402
from points import Incomplete  # noqa: E402

S, MS = 1_000_000_000, 1_000_000
# In seconds. A point every 10 s from 100 on, each ready 0.4 s after it was asked for, and the crash 5 s after the third one.
POINTS, CRASH, LOST, RUNS, ROUTED, FIRST = (100, 110, 120), 125, 127, 128, 128.1, 128.2
BEGIN, OVER = 95, 140
SEEN = round((CRASH + 0.06) * S)  # Until then the panic was not seen on the console.
HOLD = 0.03  # The machine is held still for so long, 0.1 s after a point was asked for.


def line(n, second, boot="guest-1"):
    text = f"{n} {boot} {second:.3f}"
    return f"{text} {zlib.crc32(text.encode()):08x}\n"


def written(until, boot="guest-1", first=1):
    """Ten lines a second, from BEGIN on."""
    return "".join(line(n, BEGIN + n / 10, boot) for n in range(first, round((until - BEGIN) * 10) + 1))


# What the first machine's disk has, and that of the machine from point 3, which went on to write after it.
OLD, NEW = written(CRASH), written(120) + written(130, "guest-1 ", (120 - BEGIN) * 10 + 1)


def good():
    marks = points.lines_of(written(CRASH))
    sums = points.chains(marks)

    def said(q, second, run="a", look=None):
        n = min(max(1, int((second - BEGIN) * 10)), max(marks))
        return dict(q=q, boot="guest-1", run=run, line=n, mark=marks[n], chain=sums[n], **(look or {}))

    old = [dict(ns=1, local=7)]
    old += [dict(ns=int((BEGIN + q / 20) * S), asked=int((BEGIN + q / 20 - 0.001) * S), answer=said(q, BEGIN + q / 20)) for q in range(1, (CRASH - BEGIN) * 20)]
    old.append(dict(ns=int(128.5 * S), error="ConnectionResetError: [Errno 104] Connection reset by peer"))
    new, q = [], 0
    for tick in range((OVER - BEGIN) * 5):
        q, second = q + 1, BEGIN + tick / 5
        up = second < CRASH or second >= FIRST
        new.append(dict(ns=round((second + 0.001) * S), asked=round(second * S), q=q, **(dict(answer=said(q, second)) if up else dict(error="TimeoutError: timed out"))))
    keeper = []
    for number, second in enumerate(POINTS, 1):
        keeper += [dict(what=what, point=number, ns=round((second + after) * S)) for what, after in
                   (("asked", 0), ("captured", 0.2), ("ready", 0.4), ("copying", 0.45), ("copied", 0.5), ("pinned", 0.6))]
    keeper += [dict(what="lost", ns=LOST * S), dict(what="starts", point=3, ns=LOST * S + 1), dict(what="runs", machine="mch_2", ns=RUNS * S),
               dict(what="routed", ns=round(ROUTED * S))]
    pulse, second = [], float(BEGIN)
    while second < CRASH:
        pulse.append(round(second * S))
        second += 0.005 if not any(p + 0.1 <= second < p + 0.105 for p in POINTS) else HOLD
    # What the machine from point 3 still knows: all until 120 s, and what it was asked since it went on.
    q_old, q_new = (120 - BEGIN) * 20, (120 - BEGIN) * 5
    again = next(row["q"] for row in new if row["ns"] > CRASH * S and "answer" in row)
    knows = dict(old=[[1, q_old]], new=[[1, q_new], [again, again + 3]], keeper=[[1, 90]], look=[[0, 0]])
    looks = [dict(when="before", ns=BEGIN * S, answer=said(0, BEGIN + 1, look=dict(knows={}, still="s"))),
             dict(when="after", ns=130 * S, answer=said(0, CRASH, look=dict(knows=knows, still="s")))]
    ends = {which: dict(machine=dict(id=f"mch_{n}", on=f"worker-{n}", shape=dict(devices=[dict(name="boot"), dict(name="eth0", address=f"10.64.0.{n}")])),
                        port=dict(address="192.0.2.1", port=4000, to=dict(machine=f"mch_{n}", net="eth0", port=8080)))
            for which, n in (("begin", 1), ("end", 2))}
    return dict(
        meta=dict(every=10, plain=True, a=dict(worker="worker-1"), b=dict(worker="worker-2")),
        crash=dict(asked_ns=str(CRASH * S), panic_after_ns=str(CRASH * S + 1), panic="sysrq triggered crash"),
        steps=[dict(what=points.BEGUN, ns=(BEGIN + 1) * S), dict(what="ordered", ns=CRASH * S - 1), dict(what="crashed", ns=SEEN), dict(what=points.OVER, ns=SEEN + 60 * S)],
        keeper=keeper, old=old, new=new, looks=looks, pulse=pulse, **ends,
        **{"lines-old": points.lines_of(OLD), "lines-new": points.lines_of(NEW)})


def ours():
    """The same machine with our build: nobody takes a point, the same machine goes on 2.2 s after the crash, and so does the
    connection."""
    files, back = good(), CRASH + 2.2
    files["meta"]["plain"] = False
    files["keeper"] = []
    old = [row for row in files["old"] if "answer" in row]
    asked, last = old[-1]["answer"]["q"], old[-1]["answer"]
    for n in range(1, 60 * 20):
        old.append(dict(ns=round((back + n / 20) * S), asked=round((back + n / 20 - 0.001) * S), answer=dict(last, q=asked + n)))
    files["old"] = [dict(ns=1, local=7), *old]
    new = files["new"]
    for row in new:
        if row["ns"] > back * S:
            row.pop("error", None)
            row["answer"] = dict(last, q=row["q"])
    files["pulse"] = [round((BEGIN + n * 0.005) * S) for n in range((CRASH - BEGIN) * 200)]
    files["looks"][1]["answer"]["knows"] = dict(old=[[1, asked + 9]], new=[[1, new[-1]["q"]]])
    files["end"] = copy.deepcopy(files["begin"])
    del files["lines-old"]
    files["lines-new"] = points.lines_of(OLD + written(130, first=(CRASH - BEGIN) * 10 + 1))
    return files


def saved(folder, files):
    """The same round as points.py writes it."""
    rows = {name: files[name] for name in ("steps", "keeper", "old", "new", "looks")}
    for name, said in rows.items():
        (folder / f"{name}.jsonl").write_text("".join(json.dumps(row) + "\n" for row in said))
    for name in ("meta", "begin", "crash", "end"):
        (folder / f"{name}.json").write_text(json.dumps(files[name]) + "\n")
    (folder / "pulse.txt").write_text("".join(f"{n} {ns}\n" for n, ns in enumerate(files["pulse"], 1)) + "ended 1 TimeoutError: timed out\n")
    if files["meta"]["plain"]:
        (folder / "lines-old.txt").write_text(OLD)
        (folder / "lines-new.txt").write_text(NEW)
    else:
        for name in ("lines-old.txt", "keeper.jsonl"):
            (folder / name).unlink(missing_ok=True)
        (folder / "lines-new.txt").write_text(OLD + written(130, first=(CRASH - BEGIN) * 10 + 1))
    (folder / "faults.txt").write_text("\n")
    if "stopped" in files:
        (folder / "stopped.txt").write_text(files["stopped"])
    summed(folder)


def summed(folder):
    (folder / "SHA256SUMS").write_text("".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
                                               for p in sorted(folder.iterdir()) if p.name != "SHA256SUMS"))


def faults(files):
    return {name for name, _ in points.judge(files)[0]}


def test_a_round_is_counted_with_its_numbers():
    found, numbers = points.judge(good())
    assert found == []
    # From the point to the crash are 5 s. The one at 20 questions a second was asked at 120.05 to 124.95, the one at 5 a
    # second at 120.0 to 124.8, and there are 10 lines a second.
    assert numbers["answers_gone"] == 99 + 25
    assert numbers["writes_gone"] == 5 * 10 - 1  # The last line before the crash was heard of by nobody.
    assert numbers["points"] == 3 and numbers["every"] == 10 and numbers["point_age_s"] == 5
    assert numbers["still_ms"] == [30, 30, 30] and numbers["otherwise_most_ms"] == 5
    assert numbers["ready_middle_s"] == numbers["ready_most_s"] == 0.4
    assert (numbers["noticed_s"], numbers["started_s"], numbers["routed_s"]) == (2, 1, 0.1)
    assert numbers["silent_s"] == 3.25
    assert numbers["old_ended_s"] == 3.5 and "reset by peer" in numbers["old_ended"]
    assert numbers["went_on"] and numbers["after_notice_s"] == 1.2 and numbers["first_took_s"] == 0
    assert numbers["writes_on_old_disk"] == 49 and not numbers["old_went_on"] and numbers["points_failed"] == 0
    assert numbers["same_boot_id"] and numbers["same_port"] and not numbers["same_address"] and not numbers["same_id"]
    # The new caller's last answer before came at 124.801.
    assert numbers["new_silent_s"] == 3.4 and "old_silent_s" not in numbers and numbers["panic_unsure_ms"] == 60
    assert numbers["answered_on_ms"] == 0


def test_our_half_is_counted_by_the_same_judge():
    found, numbers = points.judge(ours())
    assert found == []
    assert (numbers["answers_gone"], numbers["writes_gone"], numbers["points"], numbers["still_ms"]) == (0, 0, 0, [])
    # The last answer before came at 124.95 on the old connection. The new caller's next one came at 127.201, the old one's at 127.25.
    assert numbers["silent_s"] == 2.25 and numbers["old_went_on"] and numbers["old_silent_s"] == 2.3
    assert numbers["same_id"] and numbers["same_address"] and numbers["same_boot_id"]
    assert not {"noticed_s", "point_age_s", "still_most_ms", "old_ended_s", "writes_on_old_disk"} & numbers.keys()


class Door:
    """Answers at a port, or only takes connections and says nothing."""

    def __init__(self):
        self.quiet, self.door = False, socket.create_server(("127.0.0.1", 0), backlog=128)
        self.port, self.kept = self.door.getsockname()[1], []
        threading.Thread(target=self.run, daemon=True).start()

    def run(self):
        while True:
            try:
                one, _ = self.door.accept()
            except OSError:
                return
            if self.quiet:
                self.kept.append(one)
                continue
            with one, one.makefile("rw") as f:
                f.write(json.dumps(dict(json.loads(f.readline()), run="a")) + "\n")
                f.flush()


def test_tries_that_hang_make_no_silence_longer(tmp_path):
    door, new = Door(), None
    try:
        new = points.New("127.0.0.1", door.port, tmp_path / "new.jsonl")
        new.start()
        time.sleep(0.5)
        door.quiet = True
        time.sleep(1.45)
        door.quiet, open_again = False, points.now()
        time.sleep(0.6)
    finally:
        if new:
            new.over.set()
            new.join(5)
        door.door.close()
    rows = [json.loads(line) for line in (tmp_path / "new.jsonl").read_text().splitlines()]
    first = next(row for row in rows if "answer" in row and row["ns"] > open_again)
    # One that waited for each try to end would ask again up to 1.1 s later.
    assert first["ns"] - open_again < 0.3 * S and sum("error" in row for row in rows) >= 8
    assert sorted(row["q"] for row in rows) == list(range(1, len(rows) + 1))
    assert [row["ns"] for row in rows] == sorted(row["ns"] for row in rows)


def test_the_program_at_the_desk_acts_2_s_after_the_last_answer():
    code = (Path(points.__file__).parent / "points_keeper.py").read_text()
    door, told = Door(), dict(machine="m", name="n", net="t", on="w", every=60, address="127.0.0.1", port_id="p", list=False)
    # Without vx no point is taken, so all that it says after `lost` is that there is none to start from.
    with subprocess.Popen([sys.executable, "-I", "-c", code, "part", json.dumps(dict(told, port=door.port))], stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL, env=dict(os.environ, PATH=""), text=True) as keeper:
        time.sleep(1)
        door.quiet, quiet = True, time.monotonic()
        try:
            line = next(line for line in keeper.stdout if json.loads(line)["what"] == "lost")
            took = time.monotonic() - quiet
        finally:
            keeper.kill()
            door.door.close()
    assert line and 1.6 < took < 2.4


# A vx whose machine runs 0.7 s after it was asked for, and whose command says so later, or fails. {python} and {then} are put in.
VX = """#!{python}
import json, sys, time
from pathlib import Path
asked, words = Path(__file__).with_name("asked"), " ".join(sys.argv[1:3])
if words == "machine create":
    asked.touch()
    {then}
since = time.time() - asked.stat().st_mtime if asked.exists() else None
new = [] if since is None else [dict(id="mch_2", name="n-again", phase="running" if since > 0.7 else "starting")]
said = {{"machine capture": dict(id="pnt_1"), "point wait": dict(disks=[dict(name="boot", disk="dsk_1")]), "disk copy": dict(id="dsk_2"),
        "machine create": dict(id="mch_2"), "machine list": dict(machines=[dict(id="mch_1", name="n", phase="running"), *new])}}
print(json.dumps(said.get(words, {{}})))
"""


def desk(folder, by_list, then):
    """What the program at the desk says from the moment on in which it takes the machine for lost."""
    (folder / "vx").write_text(VX.format(python=sys.executable, then=then))
    (folder / "vx").chmod(0o755)
    with socket.socket() as nobody:  # Bound and not listening: whoever asks there is refused.
        nobody.bind(("127.0.0.1", 0))
        told = dict(machine="mch_1", name="n", net="t", on="w", every=60, address="127.0.0.1", port=nobody.getsockname()[1], port_id="p",
                    list=by_list)
        done = subprocess.run([sys.executable, "-I", "-c", (Path(points.__file__).parent / "points_keeper.py").read_text(), "part",
                               json.dumps(told)], capture_output=True, text=True, timeout=30, env=dict(os.environ, PATH=str(folder)))
    rows = [json.loads(row) for row in done.stdout.splitlines()]
    return {row["what"]: row for row in rows[next(n for n, row in enumerate(rows) if row["what"] == "lost"):]}


@pytest.mark.parametrize("by_list, seconds, by, least, most", [(True, 3, "the list", 0.7, 2), (True, 0, "the command", 0, 0.6),
                                                               (False, 3, "the command", 3, 4.5)])
def test_with_the_list_the_program_goes_on_with_whichever_says_first_that_the_machine_runs(tmp_path, by_list, seconds, by, least, most):
    said = desk(tmp_path, by_list, f"time.sleep({seconds})")
    assert said["runs"]["machine"] == "mch_2" and said["runs"]["by"] == by and "routed" in said
    assert least <= said["runs"]["t"] - said["starts"]["t"] < most


@pytest.mark.parametrize("by_list", [True, False])
def test_a_machine_that_was_refused_is_not_started_whichever_way_the_program_looks(tmp_path, by_list):
    said = desk(tmp_path, by_list, "sys.exit('no room')")
    assert "no room" in said["not started"]["why"] and not {"runs", "routed"} & said.keys()


def a_round(folder, monkeypatch, machines):
    """A round without servers. `machines` is what vx lists. Gives the round, and the list to which it writes what it does."""
    did, args = [], argparse.Namespace(source="62", to="61", desk="63", plain=True, list=True, every=10, part=0.5, points=None)
    one = points.Round(folder, args)
    one.meta = {}
    said = {("node", "list"): dict(leader="ctl-2"), ("machine", "list"): dict(machines=machines)}
    monkeypatch.setattr(points, "part", lambda server, _: dict(second="0", control=f"ctl-{server}", worker=f"worker-{server}"))
    monkeypatch.setattr(points, "on", lambda *_: "")
    monkeypatch.setattr(points, "tree", lambda: "")
    monkeypatch.setattr(one, "vx", lambda *words: said[words])
    for name in ("make", "stage", "journals"):
        monkeypatch.setattr(one, name, lambda *_, name=name: did.append(name))
    monkeypatch.setattr(one, "faults", lambda _: "")
    monkeypatch.setattr(one, "callers_begin", lambda: pytest.fail("the round went on"))
    return one, did


def test_a_round_beside_another_machine_breaks_off_before_it_makes_one(tmp_path, monkeypatch):
    one, did = a_round(tmp_path, monkeypatch, [dict(id="mch_9", name="points-1-again")])
    with pytest.raises(Incomplete, match="not of this round: mch_9$"):
        one.run()
    assert not did
    one, did = a_round(tmp_path, monkeypatch, [])
    with pytest.raises(pytest.fail.Exception, match="the round went on"):
        one.run()
    assert did == ["make"]


@pytest.mark.parametrize("why, seconds, asked", [(points.NO_ROOM, 3, 4), (points.NO_ROOM, 90, 62), ("no such disk", 3, 1)])
def test_only_a_machine_that_has_no_room_yet_is_asked_for_again_and_not_for_ever(tmp_path, monkeypatch, why, seconds, asked):
    one, _ = a_round(tmp_path, monkeypatch, [])
    clock, times = [0], []
    monkeypatch.setattr(points.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(points.time, "sleep", lambda some: clock.__setitem__(0, clock[0] + some))

    def vx(*words):
        times.append(words)
        if clock[0] < seconds:
            raise RuntimeError(f"vx on a server: exit 5: {why}")
        return dict(id="mch_1")

    monkeypatch.setattr(one, "vx", vx)
    if why == points.NO_ROOM and seconds < 60:
        assert one.with_room("machine", "create")["id"] == "mch_1"
    else:
        with pytest.raises(RuntimeError, match=why):
            one.with_room("machine", "create")
    assert times == [("machine", "create")] * asked


@pytest.mark.parametrize("stopped", [True, False])
def test_nothing_of_a_round_is_left_also_when_nobody_said_the_id_of_the_new_machine(tmp_path, monkeypatch, stopped):
    listed = [dict(id="mch_1", name="n"), dict(id="mch_2", name="n-again"), dict(id="mch_3", name="else-again"), dict(id="mch_4")]
    one, did = a_round(tmp_path, monkeypatch, listed)
    if stopped:
        (tmp_path / "stopped.txt").write_text("no machine was started from a point: the program said nothing")

    def undo(kind, word, which):
        did.append(which)
        if which == "dsk_2":
            raise RuntimeError("in use")

    monkeypatch.setattr(one, "undo", undo)
    one.told, one.made = dict(name="n"), [("disk", "remove", "dsk_1"), ("machine", "remove", "mch_1")]
    heard = [dict(what="captured", id="pnt_1"), dict(what="copying", disk="dsk_2"), dict(what="starts")]
    one.keeper = argparse.Namespace(heard=heard, close=lambda: did.append("closed"))
    one.end()
    files = ["stage", "journals"] if stopped else []
    assert did == ["closed", *files, "mch_2", "dsk_2", "pnt_1", "mch_1", "dsk_1"]
    assert "in use" in (tmp_path / "left.txt").read_text()


def test_our_half_can_lose_too():
    files = ours()
    files["looks"][1]["answer"]["knows"]["old"] = [[1, 590]]
    last = max(row["answer"]["line"] for row in files["new"] if row["ns"] < CRASH * S and "answer" in row)
    for n in list(files["lines-new"]):
        if n >= last:
            del files["lines-new"][n]
    files["old"] = [row for row in files["old"] if row["ns"] < CRASH * S] + [dict(ns=(CRASH + 1) * S, error="ConnectionResetError")]
    found, numbers = points.judge(files)
    # Of the questions of the old connection, 1 to 599, the last nine. Of the lines heard of, 1 to 299, those from 298 on.
    assert found == [] and numbers["answers_gone"] == 9 and numbers["writes_gone"] == 299 - last + 1
    assert numbers["old_went_on"] is False and numbers["old_ended_s"] == 1
    files["old"].pop()
    numbers = points.judge(files)[1]
    assert numbers["old_waited_s"] == 60.06 and not numbers["old_went_on"] and "old_ended_s" not in numbers
    files["new"] = [row for row in files["new"] if row["ns"] < CRASH * S]
    assert faults(files) == {"not_back"}


def test_what_the_round_itself_ends_after_the_watch_is_not_told_as_an_end():
    files = good()
    files["old"][-1] = dict(ns=(CRASH + 61) * S, error="ConnectionResetError")
    numbers = points.judge(files)[1]
    assert numbers["old_waited_s"] == 60.06 and "old_ended_s" not in numbers


def test_an_answer_after_the_watch_does_not_make_a_connection_go_on():
    files = good()
    files["old"][-1] = dict(files["old"][-2], ns=(CRASH + 65) * S, asked=(CRASH + 64) * S)
    assert points.judge(files)[1]["old_went_on"] is False


def test_a_connection_that_falls_silent_again_did_not_go_on():
    files = ours()
    files["old"] = [row for row in files["old"] if row["ns"] < (CRASH + 20) * S]
    numbers = points.judge(files)[1]
    assert numbers["old_went_on"] is False and 40 <= numbers["old_waited_s"] <= 41


def test_an_answer_that_came_before_the_panic_was_seen_ends_no_silence():
    files = good()
    early = dict(next(row for row in files["new"] if "answer" in row), ns=round((CRASH + 0.01) * S), asked=CRASH * S)
    files["new"] = sorted([*files["new"], early], key=lambda row: row["ns"])
    assert points.judge(files)[1]["silent_s"] == 3.19


def answered_on(files, *after):
    """The first machine's last words: answers that came so many seconds after the panic was seen."""
    last = [row for row in files["new"] if row["ns"] < CRASH * S][-1]
    late = [dict(last, ns=SEEN + round(second * S), asked=SEEN + round((second - 0.02) * S)) for second in after]
    files["new"] = sorted([*files["new"], *late], key=lambda row: row["ns"])


@pytest.mark.parametrize("made, silent", [(good, 3.12), (ours, 2.12)])
def test_a_machine_that_answers_for_a_moment_after_the_panic_has_not_come_back(made, silent):
    files = made()
    answered_on(files, 0.001, 0.02)
    found, numbers = points.judge(files)
    # The last one came 80 ms after the panic, and the silence begins with it. It is one of those that nobody may forget.
    assert found == [] and numbers["answered_on_ms"] == 80 and numbers["silent_s"] == silent and numbers["went_on"]
    assert numbers["answers_gone"] == (99 + 25 + 2 if made is good else 0)


def test_a_machine_that_answers_on_and_on_after_the_panic_shows_and_has_no_silence():
    files = good()
    answered_on(files, *(n / 5 for n in range(1, 7)))
    found, numbers = points.judge(files)
    assert "answered_on" in {name for name, _ in found} and "silent_s" not in numbers and numbers["went_on"]


def test_a_round_with_two_pauses_has_no_silence():
    files = ours()
    # Nothing came for 0.7 s, and then the last word, 40 ms after the panic was seen.
    for who in ("old", "new"):
        files[who] = [row for row in files[who] if not (CRASH - 0.7) * S < row["ns"] < SEEN]
    answered_on(files, 0.04)
    found, numbers = points.judge(files)
    assert [name for name, _ in found] == ["answered_on"] and "silent_s" not in numbers and numbers["answered_on_ms"] == 100


def test_a_machine_that_is_back_within_a_second_cannot_be_measured_and_is_not_called_lost():
    files, back = ours(), CRASH + 0.2
    last = [row for row in files["new"] if row["ns"] < CRASH * S][-1]
    files["new"] = [row for row in files["new"] if row["ns"] < CRASH * S]
    files["new"] += [dict(last, ns=round((back + n / 5) * S), asked=round((back + n / 5 - 0.01) * S)) for n in range(100)]
    found, numbers = points.judge(files)
    assert "answered_on" in {name for name, _ in found} and numbers["went_on"] and "silent_s" not in numbers


def test_a_caller_that_slept_makes_no_silence_longer_unseen():
    for asleep, late in (((CRASH + 1, CRASH + 2), 0), ((CRASH + 1, CRASH + 4), 0.5)):
        files = ours()
        files["old"] = [row for row in files["old"] if row["ns"] < CRASH * S or row["ns"] > (asleep[1] + late) * S]
        files["new"] = [row for row in files["new"] if not asleep[0] * S < row["ns"] < (asleep[1] + late) * S]
        assert faults(files) == {"caller_slept"}


def test_a_caller_that_slept_after_the_silence_changes_nothing():
    files = ours()
    files["new"] = [row for row in files["new"] if not (CRASH + 4) * S < row["ns"] < (CRASH + 6) * S]
    assert faults(files) == set()


def test_an_answer_that_came_before_its_question_shows():
    files = good()
    files["new"][-1]["asked"] = files["new"][-1]["ns"] + 1
    assert faults(files) == {"wrong_times"}


def test_a_machine_that_was_asked_for_its_memory_too_early_shows():
    files = ours()
    files["looks"][1]["ns"] = round((CRASH + 0.8) * S)
    assert faults(files) == {"looked_early"}


@pytest.mark.parametrize("made", [good, ours])
def test_the_open_connection_is_watched_for_60_s_and_no_longer(made):
    files = made()
    files["steps"][-1]["ns"] += 10 * S
    files["old"] = [row for row in files["old"] if "error" not in row]
    files["old"].append(dict(ns=SEEN + 65 * S, error="ConnectionResetError: [Errno 104] Connection reset by peer"))
    numbers = points.judge(files)[1]
    assert "old_ended_s" not in numbers and numbers["old_went_on"] == (made is ours)
    files["steps"][-1]["ns"] = SEEN + 59 * S
    assert "no_connection" in faults(files)


def test_a_pause_that_the_count_begins_in_counts_from_there_and_in_full_for_a_point():
    files = good()
    files["pulse"] = [ns for ns in files["pulse"] if not (BEGIN + 0.7) * S < ns < (BEGIN + 1.4) * S]
    assert 395 <= points.judge(files)[1]["otherwise_most_ms"] <= 405
    files["steps"][0]["ns"] = (POINTS[0] + 0.115) * S
    assert points.judge(files)[1]["still_ms"][0] == 30


def test_a_pause_before_the_count_begins_is_not_told_as_one_of_the_machine():
    files = good()
    files["pulse"] = [ns for ns in files["pulse"] if not (BEGIN + 0.2) * S < ns < (BEGIN + 0.7) * S]
    assert points.judge(files)[1]["otherwise_most_ms"] == 5
    files["pulse"] = [ns for ns in files["pulse"] if not (BEGIN + 1.2) * S < ns < (BEGIN + 1.7) * S]
    assert points.judge(files)[1]["otherwise_most_ms"] >= 500


def test_whoever_is_answered_first_ends_the_silence():
    files = ours()
    files["new"] = [row for row in files["new"] if not CRASH * S < row["ns"] < (CRASH + 3) * S]
    numbers = points.judge(files)[1]
    assert numbers["silent_s"] == 2.3 == numbers["old_silent_s"] and numbers["new_silent_s"] > 3


def test_a_machine_that_did_not_go_on_is_not_back():
    files = good()
    files["new"] = [row for row in files["new"] if row["ns"] < CRASH * S or "error" in row]
    files["stopped"] = "no machine was started from a point: vx machine create ended with 4\n"
    found, numbers = points.judge(files)
    assert found == [("not_back", files["stopped"].strip())] and numbers["went_on"] is False and numbers["still_most_ms"] == 30


def test_a_machine_that_went_on_stays_one_when_something_else_failed_later(tmp_path):
    files = good()
    files["stopped"] = "another Linux on the first server: not within 400 s\n"
    del files["end"], files["lines-old"], files["lines-new"]
    found, numbers = points.judge(files)
    assert {name for name, _ in found} == {"stopped", "no_names", "no_writes"}
    assert numbers["went_on"] and numbers["silent_s"] == 3.25 and numbers["answers_gone"] == 124 and "writes_gone" not in numbers


def test_a_crash_with_no_point_that_was_ready_counts_as_not_back(tmp_path):
    files = good()
    files["keeper"] = [one for one in files["keeper"] if one["what"] in ("asked", "captured", "lost")]
    files["keeper"].append(dict(what="not started", ns=round(127.1 * S), why="no point is ready"))
    files["new"] = [row for row in files["new"] if row["ns"] < CRASH * S or "error" in row]
    saved(tmp_path, files)
    code, names, words, numbers = points.look(tmp_path)
    assert (code, names) == (1, ["not_back"]) and words.startswith("NOT BACK") and numbers["points"] == 0


def test_the_newest_point_is_the_one_that_was_ready_when_the_program_acted():
    files = good()
    files["keeper"] += [dict(what="asked", point=4, ns=round(124.9 * S)), dict(what="ready", point=4, ns=round(125.3 * S))]
    assert faults(files) == {"not_the_last_point"}
    next(one for one in files["keeper"] if one["what"] == "starts")["point"] = 4
    found, numbers = points.judge(files)
    assert found == [] and numbers["points"] == 3 and numbers["point_age_s"] == 0.1


def test_a_point_that_was_refused_is_as_old_as_the_last_time_it_was_asked_for():
    files = good()
    files["keeper"].insert(next(n for n, one in enumerate(files["keeper"]) if one["what"] == "captured" and one["point"] == 3),
                           dict(what="asked", point=3, ns=round(120.1 * S)))
    assert points.judge(files)[1]["point_age_s"] == 4.9


def test_a_point_that_failed_is_counted():
    files = good()
    files["keeper"].insert(5, dict(what="failed", point=9, ns=101 * S, why="x"))
    files["keeper"].insert(5, dict(what="asked", point=9, ns=101 * S))
    assert points.judge(files)[1]["points_failed"] == 1


def test_a_line_that_no_caller_heard_of_is_missed_all_the_same():
    for files, more in ((ours(), set()), (good(), {"old_disk"})):
        for who in ("old", "new"):
            files[who] = [row for row in files[who] if row.get("answer", {}).get("line") != 173]
        text = f"173 guest-1 {BEGIN}.000"
        # On both disks it is another line, and each of them is whole by itself.
        for disk in files.keys() & {"lines-old", "lines-new"}:
            files[disk][173] = f"{zlib.crc32(text.encode()):08x}"
        assert faults(files) == {"unsure_lines"} | more
        del files["lines-new"][173]
        assert faults(files) == {"wrong_lines"} | more


def test_a_pulse_that_began_late_shows_without_points_too():
    files = ours()
    pulse_began_late(files)
    assert faults(files) == {"no_cost"}


def silent_before(files):
    files["old"] = [row for row in files["old"] if not (CRASH - 2) * S < row["ns"] < CRASH * S]


def two_starts(files):
    files["new"][3]["answer"]["run"] = "0"


def no_pulse(files):
    files["pulse"] = [ns for ns in files["pulse"] if ns < 105 * S]


def pulse_ended_early(files):
    files["pulse"] = [ns for ns in files["pulse"] if ns < (CRASH - 2) * S]


def anew(files):
    for row in files["new"][-3:]:
        row["answer"]["run"] = "b"


def older_point(files):
    next(one for one in files["keeper"] if one["what"] == "starts")["point"] = 2


def other_memory(files):
    files["looks"][1]["answer"]["still"] = "t"


def hole(files):
    del files["lines-new"][7]


def port_elsewhere(files):
    files["end"]["port"]["to"]["machine"] = "mch_1"


def on_the_first_worker(files):
    files["end"]["machine"]["on"] = "worker-1"


def looked_at_another(files):
    files["looks"][1]["answer"]["run"] = "b"


def answered_too_early(files):
    row = next(row for row in files["new"] if row["ns"] > (CRASH + 1.1) * S)
    row["answer"] = dict(files["new"][0]["answer"], q=row["q"])


def test_an_answer_before_the_program_acted_leaves_no_time_that_nobody_can_explain():
    files = good()
    answered_too_early(files)
    numbers = points.judge(files)[1]
    assert not {"silent_s", "new_silent_s", "old_silent_s", "first_took_s", "after_notice_s"} & numbers.keys() and numbers["went_on"]


def ended_before(files):
    files["old"][-1]["ns"] = (CRASH - 1) * S + 1


def pulse_began_late(files):
    files["pulse"] = [ns for ns in files["pulse"] if ns > 105 * S]


def lost_on_the_old_disk(files):
    last = [row for row in files["new"] if row["ns"] < CRASH * S][-1]["answer"]["line"]
    del files["lines-old"][last]


@pytest.mark.parametrize("plant, name", [(anew, "started_anew"), (older_point, "not_the_last_point"), (other_memory, "wrong_memory"),
                                         (hole, "wrong_lines"), (lost_on_the_old_disk, "old_disk"),
                                         (port_elsewhere, "wrong_port"), (on_the_first_worker, "wrong_worker"),
                                         (looked_at_another, "wrong_memory"), (answered_too_early, "early"),
                                         (ended_before, "ended_before"), (pulse_began_late, "no_cost"), (silent_before, "silent_before"),
                                         (no_pulse, "no_cost"), (pulse_ended_early, "no_cost")])
def test_a_planted_fault_has_its_name(plant, name):
    files = good()
    plant(files)
    assert faults(files) == {name}


def test_what_is_still_known_is_not_counted_as_gone():
    files = good()
    files["looks"][1]["answer"]["knows"]["old"] = [[1, 10_000]]
    assert points.judge(files)[1]["answers_gone"] == 25


def test_a_longer_hold_shows():
    files = good()
    at = next(n for n, ns in enumerate(files["pulse"]) if ns >= 110.2 * S)
    del files["pulse"][at:at + 40]
    numbers = points.judge(files)[1]
    assert numbers["still_most_ms"] == 205 and numbers["still_middle_ms"] == 30


def test_a_hold_that_began_before_its_point_was_asked_for_is_still_that_points():
    files = good()
    files["pulse"] = [ns for ns in files["pulse"] if not 109.9 * S < ns < 110.05 * S]
    numbers = points.judge(files)[1]
    assert numbers["still_most_ms"] >= 145 and numbers["otherwise_most_ms"] == 5


def test_an_answer_of_a_new_start_ends_no_silence():
    files = good()
    next(row for row in files["new"] if row["ns"] > CRASH * S and "answer" in row)["answer"]["run"] = "b"
    found, numbers = points.judge(files)
    assert [name for name, _ in found] == ["started_anew"] and numbers["silent_s"] == 3.45


def test_a_connection_that_answered_once_more_and_ended_did_not_go_on():
    files = good()
    files["old"].insert(-1, dict(files["old"][-2], ns=round((CRASH + 1.1) * S), asked=CRASH * S))
    numbers = points.judge(files)[1]
    assert numbers["old_went_on"] is False and "old_silent_s" not in numbers and numbers["old_ended_s"] == 3.5


def test_a_machine_that_started_twice_before_the_crash_shows():
    files = good()
    two_starts(files)
    # The memory that was looked at is then not that of all answers either.
    assert faults(files) == {"started_before", "wrong_memory"}


def test_a_program_that_took_the_machine_for_lost_too_early_shows():
    files = good()
    next(one for one in files["keeper"] if one["what"] == "lost")["ns"] = (CRASH - 1) * S
    assert "lost_before" in faults(files)


@pytest.mark.parametrize("name", ["crash", "steps"])
def test_a_round_without_a_panic_is_incomplete(name):
    files = good()
    files[name] = type(files[name])()
    with pytest.raises(Incomplete, match="did not crash"):
        points.judge(files)


def test_a_line_that_is_not_whole_is_refused():
    with pytest.raises(Incomplete):
        points.lines_of(line(1, 100)[:-3] + "\n")


def test_the_made_up_round_is_not_changed_by_the_judge():
    files = good()
    before = copy.deepcopy(files)
    points.judge(files)
    assert files == before


def test_the_files_of_a_round_say_the_same(tmp_path):
    saved(tmp_path, good())
    code, names, words, numbers = points.look(tmp_path)
    assert (code, names, numbers) == (0, [], points.judge(good())[1]) and words.startswith("COUNTED")
    (tmp_path / "old.jsonl").write_text((tmp_path / "old.jsonl").read_text().replace("guest-1", "guest-2", 1))
    assert points.look(tmp_path)[0] == 2 and "old.jsonl was changed" in points.look(tmp_path)[2]


JOURNALS = ("journal-a-end.txt", "journal-b-end.txt")


def test_a_round_without_the_journals_of_its_servers_counts_the_same_and_says_so(tmp_path):
    saved(tmp_path, good())
    for name in JOURNALS:
        (tmp_path / name).write_text(f"what the server of {name} wrote\n")
    summed(tmp_path)
    whole = points.look(tmp_path)
    assert whole[0] == 0 and "not in this folder" not in whole[2]
    (tmp_path / JOURNALS[1]).unlink()
    one = points.look(tmp_path)
    assert one[2] == f"{whole[2]}\n  {points.APART} {JOURNALS[1]}"
    (tmp_path / JOURNALS[0]).unlink()
    none = points.look(tmp_path)
    assert (none[0], none[1], none[3]) == (whole[0], whole[1], whole[3]) and none[2] == f"{whole[2]}\n  {points.APART} {' '.join(JOURNALS)}"
    (tmp_path / JOURNALS[0]).write_text("something else\n")
    assert points.look(tmp_path)[0] == 2 and f"{JOURNALS[0]} was changed" in points.look(tmp_path)[2]


@pytest.mark.parametrize("name", ["lines-old.txt", "keeper.jsonl", "crash.json", "end.json", "faults.txt"])
def test_no_other_file_of_a_round_may_be_missing(tmp_path, name):
    saved(tmp_path, good())
    (tmp_path / name).unlink()
    assert points.look(tmp_path)[0] == 2 and name in points.look(tmp_path)[2]


@pytest.mark.parametrize("name, code", [("broke_off.txt", 2), ("faults.txt", 3)])
def test_a_round_that_broke_off_or_lost_its_computer_has_no_number(tmp_path, name, code):
    saved(tmp_path, good())
    (tmp_path / name).write_text("something\n")
    summed(tmp_path)
    assert points.look(tmp_path)[0] == code and points.look(tmp_path)[3] == {}


def test_a_file_that_the_list_does_not_have_is_noticed_and_so_is_an_empty_list(tmp_path):
    saved(tmp_path, good())
    (tmp_path / "more.txt").write_text("x\n")
    assert points.look(tmp_path)[0] == 2 and "more.txt" in points.look(tmp_path)[2]
    (tmp_path / "SHA256SUMS").write_text("")
    assert points.look(tmp_path)[0] == 2


def test_the_sums_of_the_programs_that_three_sh_lays_beside_a_round_have_to_be_of_that_round(tmp_path):
    files, has = ours(), {f"virtax-{name}": f"{name}-1" for name in ("control", "worker", "vmm", "console")}
    files["meta"].update(a=dict(worker="worker-2", programs=has), b=dict(worker="worker-3", programs=has))
    files["begin"]["machine"]["on"] = files["end"]["machine"]["on"] = "worker-2"
    laid = "".join(f"server {n} {name} {name[7:]}-1\n" for n, name in sorted(points.THERE))
    saved(tmp_path, files)
    beside = tmp_path / "programs.txt"
    beside.write_text(laid)
    assert points.look(tmp_path)[0] == 0
    rows = laid.splitlines(True)
    for other in (laid.replace("vmm-1", "vmm-2"), laid.replace("server 2", "server 3"), "".join(rows[:-1]), laid + rows[-1], ""):
        beside.write_text(other)
        assert points.look(tmp_path)[0] == 2 and "programs.txt" in points.look(tmp_path)[2], other
    beside.write_text("a word\n")
    assert points.look(tmp_path)[0] == 2
    beside.unlink()
    plain = {**good(), "meta": {**files["meta"], "plain": True}}
    saved(tmp_path, plain)
    beside.write_text(laid)
    assert points.look(tmp_path)[0] == 2 and "programs.txt" in points.look(tmp_path)[2]


def test_a_number_of_the_pulse_that_is_missing_is_noticed(tmp_path):
    saved(tmp_path, good())
    pulse = tmp_path / "pulse.txt"
    pulse.write_text("".join(line for line in pulse.read_text().splitlines(True) if not line.startswith("7 ")))
    summed(tmp_path)
    assert points.look(tmp_path)[0] == 2 and "a number of the pulse" in points.look(tmp_path)[2]
