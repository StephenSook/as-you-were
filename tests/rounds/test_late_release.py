# SPDX-License-Identifier: Apache-2.0
"""What late_release.py makes of a round, on made ones: each of its words comes from what a round really shows."""
import json
import threading
import time

import pytest

import late_release

PANIC = 1_000_000.0
NAMED = "raise-next: machine mch_1 does NOT go on: processor 1: the server's processor 3 stopped only when the copying had begun"
GONE_ON = "raise-next: machine mch_1 goes on"
OLD, NEW = "11111111-old", "22222222-new"


def a_round(folder, said, answers, beats, waiting="", held="processor 3 had no time for 3001 ms", panics=1):
    lines = [[1.0, "o", "[  60.0] Kernel panic - not syncing: planted: processor 3 gets no time\r\n"]] * panics
    lines += [[at + 1.0, "o", f"\x1b[0m{line}\r\n"] for at, line in said]
    first = {"version": 2, "width": 200, "height": 50, "timestamp": int(PANIC - 1), "began": PANIC - 1}
    (folder / "console.cast").write_text("\n".join(map(json.dumps, [first, *lines])) + "\n")
    (folder / "late.txt").write_text(held + "\n")
    rows = [{"began": PANIC + at, "ended": PANIC + at, "answer": {"boot": boot, "counts": [1, 1]}} for at, boot in answers]
    rows.append({"began": PANIC + 1, "ended": PANIC + 1.5, "error": "TimeoutError"})
    (folder / "caller.jsonl").write_text("\n".join(map(json.dumps, rows)) + "\n")
    (folder / "beats.txt").write_text("".join(f"{int((PANIC + at) * 1e9)} {boot}\n" for at, boot in beats))
    (folder / "machine.txt").write_text(f"Waiting for  {waiting}\n")


BEGUN_AGAIN = {"said": [(3.0, NAMED)], "answers": [(-1, OLD), (0.1, OLD), (40, NEW)], "beats": [(-1, OLD), (0.0, OLD), (39, NEW)], "waiting": NAMED}
WENT_ON = {"said": [(3.0, GONE_ON)], "answers": [(-1, OLD), (6, OLD)], "beats": [(-1, OLD), (6, OLD)]}


@pytest.mark.parametrize("change, word", [
    ({}, "REFUSED"),
    # One place alone names the reason.
    ({"said": [(3.0, GONE_ON)]}, "WRONG"),
    ({"waiting": ""}, "WRONG"),
    # The old start answers after the crash, or wrote on its disk then and nobody heard of it.
    ({"answers": [(-1, OLD), (6, OLD), (40, NEW)]}, "WENT ON"),
    ({"beats": [(-1, OLD), (6, OLD), (39, NEW)]}, "WENT ON"),
    ({"answers": [(-1, OLD), (0.1, OLD)]}, "INCOMPLETE"),
    ({"answers": [(40, NEW)]}, "INCOMPLETE"),
    ({"held": "ptrace 0x4206 of thread 1: Operation not permitted"}, "INVALID"),
    ({"panics": 0}, "INVALID"),
])
def test_what_a_machine_that_began_again_is_called(tmp_path, change, word):
    a_round(tmp_path, **{**BEGUN_AGAIN, **change})
    assert late_release.judge(tmp_path).startswith(word + " ")


@pytest.mark.parametrize("why, look, word", [
    ("processor 1: its registers were in a processor that did not write them down", "TOO LATE", "REFUSED"),
    # The other reason says that it stopped before the look was over, and then the round has not played what it was to play.
    ("processor 1: the server's processor 3 stopped only when the copying had begun", "TOO LATE", "WRONG"),
    ("processor 1: its registers were in a processor that did not write them down", "", "INCOMPLETE"),
])
def test_a_processor_that_stops_after_the_look(tmp_path, why, look, word):
    said = f"raise-next: machine mch_1 does NOT go on: {why}"
    a_round(tmp_path, **{**BEGUN_AGAIN, "said": [(3.0, said)], "waiting": said})
    (tmp_path / "unseen.txt").write_text("it stops after the look, after 1450 ms\n")
    (tmp_path / "look.txt").write_text(f"processor 3: stopped -238441.676 us before the copying, had a machine's, number 1, {look}\n")
    assert late_release.judge(tmp_path).startswith(word + " ")


def test_what_a_machine_that_went_on_is_called(tmp_path, capsys):
    a_round(tmp_path, **WENT_ON)
    assert late_release.judge(tmp_path) == (
        "WENT ON it is the same start of the machine as before the crash, and nothing says that a processor stopped too late")
    said = capsys.readouterr().out
    assert "   3.000 s  raise-next: machine mch_1 goes on" in said
    assert "on its disk: the start 11111111 of before wrote from -1.0 s to +6.0 s, 2 times" in said


def test_the_console_is_kept_with_the_time_of_each_line(tmp_path):
    source, cast = tmp_path / "console.txt", tmp_path / "console.cast"
    source.write_bytes(b"before\n")
    threading.Thread(target=late_release.record, args=(source, 7, cast), daemon=True).start()
    until = time.monotonic() + 10
    with open(source, "ab", buffering=0) as out:
        # A character of three bytes comes in two pieces.
        for piece in ("one\n".encode(), "e\u2026d\n".encode()[:2], "e\u2026d\n".encode()[2:]):
            out.write(piece)
            time.sleep(0.2)
    while cast.read_text(encoding="utf-8").count("\n") < 3 and time.monotonic() < until:
        time.sleep(0.05)
    first, *rest = map(json.loads, cast.read_text(encoding="utf-8").splitlines())
    assert first["version"] == 2 and abs(first["began"] - time.time()) < 15
    assert [text for *_, text in rest] == ["one\n", "e\u2026d\n"] and rest[0][0] < rest[1][0]


def test_an_answer_counts_only_when_it_was_asked_for_later(tmp_path):
    file = tmp_path / "caller.jsonl"
    rows = [{"began": 5.0, "answer": {}}, {"began": 9.0, "error": "TimeoutError"}]
    file.write_text("\n".join(map(json.dumps, rows)) + '\n{"began": 9.5, "ans')
    assert late_release.heard(file, 4) and not late_release.heard(file, 6)
