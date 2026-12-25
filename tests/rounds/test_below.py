# SPDX-License-Identifier: Apache-2.0
"""What below.py makes of the raw output."""
import io
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tarfile
import threading
import time

import pytest

import below

RECORDED = Path(__file__).resolve().parents[2] / "results/traps-below"
STOP = 'round: stop {"me":"1","sent":2,"got":2}\n'


def line(number, missed, up):
    return f"1798135730767275368 n={number} me=1 bad_traps={missed} bad_blocks=0 up={up}\n"


def pack(file, rounds):
    with tarfile.open(file, "w:xz") as archive:
        for name, texts in rounds.items():
            for of, text in texts.items():
                member = tarfile.TarInfo(f"{name}/{of}")
                member.size = len(text)
                archive.addfile(member, io.BytesIO(text.encode()))


def told(lines, processors=2, console=STOP):
    """What a round of cpu.sh leaves, as far as it is read here."""
    return {"far.txt": "".join(lines), "console.txt": console, "round.json": json.dumps({"processors": processors})}


def whole(lost, console="[    1.5] a line\n[  100.500000] reboot: Restarting system\r\n"):
    """What a round of traps-crash.sh leaves: it stood still in turn 100 of 1,100."""
    lines = ["begin " + json.dumps({"processors": 1, "turns": 1100})]
    lines += ["lost " + json.dumps({"processor": 0, "kind": "busy", "turn": turn, "lost": 1, "of": 91}) for turn in lost]
    lines += ["stood " + json.dumps({"processor": 0, "turn": 100, "from": 10, "to": 11})]
    lines += ["end " + json.dumps({"processor": 0, "kind": kind, "turns": 1100, "with_loss": len(lost) if kind == "busy" else 0})
              for kind in ("busy", "quiet")]
    return {"traps.txt": "\n".join(lines), "console.txt": console}


def planted(lost):
    """The same with one trap left out on purpose in turn 700."""
    text = whole([turn for turn, _ in lost])["traps.txt"].replace('"turns": 1100}', '"turns": 1100, "planted": 700}', 1)
    for turn, many in lost:
        text = text.replace(f'"turn": {turn}, "lost": 1,', f'"turn": {turn}, "lost": {many},')
    return {"traps.txt": text}


@pytest.mark.parametrize("missed, says", [
    ((0, 0, 0, 0), (0, None)),
    ((0, 0, 0, 1), (0, 250)),
    # What was missed before the crash is not missed again after it.
    ((0, 1, 1, 1), (1, None)),
    ((1, 1, 1, 2), (1, 250)),
])
def test_what_is_missed_after_the_crash_is_told_from_before(missed, says):
    ups = (0, 10_000_000, 900_000_000, 1_150_000_000)
    assert below.crashed(told([line(at + 1, *of) for at, of in enumerate(zip(missed, ups))]))[:2] == says


def test_a_round_that_did_not_go_on_is_refused():
    with pytest.raises(ValueError, match="nothing after its crash"):
        below.crashed(told([line(1, 0, 0), line(2, 0, 1)]))


@pytest.mark.parametrize("lost, says", [
    ((), (0, None)),
    ((99,), (1, None)),
    # A thousand turns in at most 100.5 s: the fifth one after that of the crash was over after six of them at the latest.
    ((99, 105, 300), (1, 603)),
])
def test_a_machine_that_tells_only_turns_says_when_at_the_latest(lost, says):
    assert below.over(whole(lost)) == says


def test_a_server_whose_end_is_not_told_is_refused():
    with pytest.raises(ValueError, match="does not say when"):
        below.over(whole((105,), console="[    1.5] a line\n"))


def test_the_facts_are_what_was_counted(tmp_path, capsys, monkeypatch):
    tmp_path = tmp_path / "traps-below"
    tmp_path.mkdir()
    for how, missed in (("free", 3), ("apart", 0), ("mixed", 5)):
        lines = ["begin " + json.dumps({"processors": 1, "turns": 9})]
        lines += ["lost " + json.dumps({"processor": 0, "kind": "busy", "turn": turn, "lost": 1, "of": 91}) for turn in range(missed)]
        lines += ["end " + json.dumps({"processor": 0, "kind": kind, "turns": 9, "with_loss": missed if kind == "busy" else 0})
                  for kind in ("busy", "quiet")]
        (tmp_path / f"{how}-1-2").mkdir()
        (tmp_path / f"{how}-1-2" / "traps.txt").write_text("\n".join(lines))
    after = tmp_path / "after-a-crash"
    after.mkdir()
    clean, missed = ([line(1, 0, 0), line(2, 0, 1), line(3, 0, 900_000_000), line(4, more, 1_150_000_000)] for more in (0, 1))
    pack(after / "apart-1.tar.xz", {"a": told(clean)})
    pack(after / "loose-1.tar.xz", {"a": told(missed)})
    pack(after / "whole-1.tar.xz", {"a": whole((105,))})
    # The loss in turn 700 of the second one is planted, but only one trap of the two.
    (tmp_path / "at-once").mkdir()
    pack(tmp_path / "at-once" / "two.tar.xz", {"a": {"where.txt": "a server"}, "a/1": whole((7, 100, 105)), "a/2": planted(((3, 1), (700, 1))),
                                               "a/3": planted(((700, 2),))})
    (tmp_path / "at-once" / "two.txt").write_text("build abc\n")
    (after / "apart.txt").write_text("tree apart of a build\n")
    late = [line(1, 1, 0), line(2, 1, 1), line(3, 1, 0), line(4, 2, 5_000_000_000)]
    silent = [line(1, 0, 0), line(2, 0, 1)]
    monkeypatch.setattr(below, "LOOSE", ("in-folders", "in-a-pack"))
    # One processor alone, and a round that did not go on, are not counted.
    for name, of in (("1", told(clean)), ("2", told(missed)), ("3", told(late)), ("4", told(missed, processors=1))):
        (tmp_path.parent / "in-folders" / name).mkdir(parents=True)
        for file, text in of.items():
            (tmp_path.parent / "in-folders" / name / file).write_text(text)
    pack(tmp_path.parent / "in-a-pack.tar.xz", {"a": told(clean), "b": told(silent), ".": {"where.txt": "a server"}})
    below.count(tmp_path)
    said = capsys.readouterr().out
    facts = [json.loads(one[5:]) for one in said.splitlines() if one.startswith("FACT ")]
    assert {fact["id"]: (fact["value"], fact["n"]) for fact in facts} == {
        "traps-below-loose": (3, 9), "traps-below-mixed": (5, 9), "traps-apart-after-a-crash": (1, 1),
        "traps-loose-after-a-crash": (3, 5), "traps-loose-soon-after-a-crash": (603, 2),
        "traps-loose-latest-after-a-crash": (5000, 3), "traps-at-once-before": (2, 594), "traps-at-once-after": (3, 6006)}
    assert "1 more did not go on" in said


def test_where_a_thread_runs_is_written_down_at_each_change(tmp_path, monkeypatch):
    first, second, *_ = sorted(os.sched_getaffinity(0))
    busy = subprocess.Popen([sys.executable, "-c", "while True: pass"])
    monkeypatch.setattr(below, "threads", lambda pid: [pid])
    os.sched_setaffinity(busy.pid, {first})

    def move():
        for core in (second, first):
            time.sleep(0.2)
            os.sched_setaffinity(busy.pid, {core})
        time.sleep(0.2)
        signal.raise_signal(signal.SIGTERM)

    before = signal.getsignal(signal.SIGTERM)
    threading.Thread(target=move).start()
    try:
        below.looked(busy.pid, tmp_path / "ran-at.txt")
    finally:
        signal.signal(signal.SIGTERM, before)
        busy.kill()
        busy.wait()
    *changes, end = (tmp_path / "ran-at.txt").read_text().splitlines()
    assert [one.split()[1:] for one in changes][-3:] == [["0", str(core)] for core in (first, second, first)]
    apart = [int(late.split()[0]) - int(early.split()[0]) for early, late in zip(changes[-3:], changes[-2:])]
    assert all(150e6 < one < 400e6 for one in apart), apart
    assert end.startswith("looked ") and float(end.split()[-3]) < 100, end


def test_a_thread_is_moved_soon_after_each_word_and_at_no_other_time(tmp_path, monkeypatch):
    busy = subprocess.Popen([sys.executable, "-c", "while True: pass"])
    monkeypatch.setattr(below, "threads", lambda pid: [pid])
    room = os.sched_getaffinity(busy.pid)
    (tmp_path / "said.txt").write_text("")

    def speak():
        with open(tmp_path / "said.txt", "a", buffering=1) as said:
            for rest in (1, 0.1, 1):
                time.sleep(rest)
                said.write("goes on\n")
            time.sleep(0.6)
        signal.raise_signal(signal.SIGTERM)

    before = signal.getsignal(signal.SIGTERM)
    threading.Thread(target=speak).start()
    try:
        below.looked(busy.pid, tmp_path / "looked.txt", tmp_path / "said.txt", 0)
        assert os.sched_getaffinity(busy.pid) == room
    finally:
        signal.signal(signal.SIGTERM, before)
        busy.kill()
        busy.wait()
    # The second word came only 0.1 s after the first.
    said, moved = below.where((tmp_path / "looked.txt").read_text())
    assert len(said) == 2 and 1e9 < said[1] - said[0] < 1.3e9
    for one in said:
        assert 40 < sum(one <= when <= one + 420e6 for when in moved[0]) < 100
    assert sum(not any(one <= when <= one + 420e6 for one in said) for when in moved[0]) < 10


def crash_round(folder, soon, later, number=2, goes_on=True):
    """A round of cpu.sh whose busy thread moved so often within 407 ms after the comeback, and later in the 10 s that it had."""
    folder.mkdir(parents=True)
    second = 1_000_000_000
    lines = [f"{at} n={n} me=1 bad_traps=0 bad_blocks=0 up={at}\n" for n, at in ((1, 1 * second), (2, 2 * second), (3, 4 * second), (4, 14 * second))]
    (folder / "far.txt").write_text(f"{second} called\n" + "".join(lines if goes_on else lines[:2]))
    (folder / "console.txt").write_text(STOP)
    (folder / "round.json").write_text(json.dumps({"processors": 2, "crash": number}))
    # Before the comeback, and of another thread: neither counts.
    moved = [f"{second} {of} 0\n" for of in range(4)] + [f"{2 * second + 5} {number} 1\n", f"{4 * second + 9} {number - 1} 1\n"]
    moved += [f"{4 * second + 1000 * (at + 1)} {number} {at % 2}\n" for at in range(soon)]
    moved += [f"{5 * second + 1000 * at} {number} {at % 2 + 2}\n" for at in range(later)]
    (folder / "looked.txt").write_text("".join(moved) + "looked 9 times, at the most 1.0 ms apart\n")


@pytest.mark.parametrize("rounds, says", [
    ([(0, 3)] * 9 + [(2, 3)], "OUT in 1 of 10 rounds its thread moved within 407 ms"),
    ([(0, 3)] * 8 + [(2, 3)] * 2, "OPEN in 2 of 10 rounds its thread moved within 407 ms"),
])
def test_what_the_moves_after_a_crash_say(tmp_path, capsys, rounds, says):
    for at, (soon, later) in enumerate(rounds):
        crash_round(tmp_path / f"2-busy-{at}", soon, later)
    below.moves(tmp_path)
    assert says in capsys.readouterr().out


def test_too_few_rounds_give_no_answer(tmp_path):
    for at in range(10):
        crash_round(tmp_path / f"2-busy-{at}", 2, 0, goes_on=at < 7)
    with pytest.raises(ValueError, match="7 rounds went on, and it takes 8"):
        below.moves(tmp_path)


def pauses(folder, moved, monkeypatch, with_loss):
    """A machine that was paused 120 times, whose thread was moved so often soon after each."""
    folder.mkdir()
    second = 1_000_000_000
    lines = ["1 0 0\n", "2 said\n"]
    for pause in range(1, 121):
        lines.append(f"{3 * second * pause} said\n")
        lines += [f"{3 * second * pause + 1000 * (at + 1)} 0 {at % 2 + 1}\n" for at in range(moved)]
        lines.append(f"{3 * second * pause + second} 0 5\n")
    (folder / "looked.txt").write_text("".join(lines) + "looked 9 times, at the most 1.0 ms apart\n")
    monkeypatch.setattr(below.traps, "after_pauses", lambda *_: ({"planted": 0}, [set(range(with_loss)), set()], 0))


@pytest.mark.parametrize("with_loss, soon, says", [
    # 80 moves after each pause, and a loss after 60 of 120: a move loses in 0.86 of 100. One move in each comeback makes 0.8 of 88.
    (60, 1, "NOT ENOUGH 0.8 of 88 rounds"),
    (60, 4, "OPEN 3.0 of 88 rounds"),
    (60, 6, "ENOUGH 4.5 of 88 rounds"),
    (0, 9, "NOT ENOUGH 0.0 of 88 rounds"),
    (120, 1, "ENOUGH 88.0 of 88 rounds"),
])
def test_whether_the_moves_are_enough(tmp_path, capsys, monkeypatch, with_loss, soon, says):
    for at in range(10):
        crash_round(tmp_path / "crashes" / f"2-busy-{at}", soon, 0)
    pauses(tmp_path / "paused", 80, monkeypatch, with_loss)
    below.enough(tmp_path / "paused", tmp_path / "crashes")
    assert capsys.readouterr().out.splitlines()[-1].startswith(says)


def test_the_moves_soon_after_a_pause_are_told_from_the_others(tmp_path, capsys):
    paused = [{"processor": of, "turn": 9, "from": at, "to": at + 1.3} for at in (100, 103) for of in (0, 1)]
    (tmp_path / "traps.txt").write_text("".join(f"paused {json.dumps(one)}\n" for one in paused))
    # The first line of a thread is no move, and the second processor of this server is off.
    moved = [(99.9, 0), (99.95, 0), (100.5, 0), (101.29, 0), (101.31, 0), (101.7, 0), (101.72, 0), (104.5, 0), (104.6, 1), (104.8, 0), (200, 0)]
    lines = [f"{round(at * 1e9)} {of} 3\n" for at, of in moved]
    (tmp_path / "looked.txt").write_text("".join(lines))
    with pytest.raises(ValueError, match="did not look until the end"):
        below.paused(tmp_path)
    (tmp_path / "looked.txt").write_text("".join(lines) + "looked 9 times, at the most 1.0 ms apart\n")
    below.paused(tmp_path)
    assert capsys.readouterr().out == "2 pauses in 6 s: the thread of the server moved 7 times, 3 of them within 407 ms after a pause\n"


def test_the_moves_of_the_round_on_record(capsys):
    below.paused(RECORDED / "paused-planted")
    assert "moved 105 times, 9 of them within 407 ms after a pause" in capsys.readouterr().out


def test_the_script_starts_it_so_that_it_finds_what_it_needs(tmp_path):
    options, = re.findall(r'python3 (.*)"\$here/below\.py"', Path(below.__file__).with_name("below.sh").read_text())
    done = subprocess.run([sys.executable, *options.split(), below.__file__, "count", tmp_path], cwd=tmp_path, capture_output=True, text=True)
    assert "has no run with the threads free" in done.stderr, done.stderr


def test_a_series_that_is_not_there_is_not_passed_over(tmp_path, monkeypatch):
    monkeypatch.setattr(below, "LOOSE", ("away",))
    with pytest.raises(FileNotFoundError):
        below.loose(tmp_path)


def test_a_folder_without_runs_is_refused(tmp_path):
    with pytest.raises(ValueError, match="no run"):
        below.count(tmp_path)


def test_the_recorded_rounds_are_counted_again(capsys):
    """Those with a crash are packed, so nothing else reads them."""
    assert len(list(RECORDED.glob("after-a-crash/*.tar.xz"))) == 14
    below.count(RECORDED)
    assert capsys.readouterr().out == (RECORDED / "count.txt").read_text()
