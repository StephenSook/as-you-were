# SPDX-License-Identifier: Apache-2.0
"""sentence_judge.py on made-up rounds: one that went on, and each way in which one does not."""
import json

import pytest

import sentence_judge as judge

S = 1_000_000_000


def stream(texts, end=True, chunked=True):
    """An HTTP answer of llama.cpp's server: one event a piece, and the end mark last."""
    lines = [b"data: " + json.dumps({"content": t, "stop": False}).encode() + b"\n\n" for t in texts]
    if end:
        lines.append(b'data: {"content": "", "stop": true}\n\n')
    if not chunked:
        return b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n\r\n" + b"".join(lines)
    body = b"".join(b"%x\r\n%s\r\n" % (len(line), line) for line in lines) + (b"0\r\n\r\n" if end else b"")
    return b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n" + body


def made(tmp_path, takeover=True, words=20, crash_after=4, silence=3 * S, end=True, again=None, boot_after="b1",
         pid_after=("7",), port_after=40000, extra_pause=None, extra=None):
    """A folder as sentence.py writes it. One piece a tenth of a second, and the crash after `crash_after` of them."""
    texts = [f" w{i}" for i in range(words)]
    (tmp_path / "meta.json").write_text(json.dumps(dict(takeover=takeover, crash=True)) + "\n")
    (tmp_path / "answer.bin").write_bytes(stream(texts if end else texts[:crash_after], end=end))
    (tmp_path / "again.bin").write_bytes(stream(again if again is not None else texts))
    t, rows = 10 * S, [dict(answer="answer", asked_ns=10 * S - S // 10)]
    times = []
    for i in range(words if end else crash_after):
        t += S // 10
        if i == crash_after:
            t += silence
        if extra_pause is not None and i == extra_pause:
            t += judge.BOUND_NS if extra is None else extra
        times.append(t)
        rows.append(dict(answer="answer", t_ns=t, size=10))
    rows.append(dict(answer="answer", end_ns=t + 1, ended=end, error=None if end else "ConnectionResetError: reset"))
    rows += [dict(answer="again", asked_ns=t + 5 * S), dict(answer="again", t_ns=t + 6 * S, size=10)]
    (tmp_path / "pieces.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    order = times[crash_after - 1] + S // 20
    (tmp_path / "crash.json").write_text(json.dumps(dict(order_ns=order)) + "\n" + json.dumps(dict(said_ns=order + S)) + "\n")
    wire = [dict(answer="answer", when="before", found=[dict(socket=5, port=40000, to_port=31000, state=1)]),
            dict(answer="answer", when="after", found=[dict(socket=5, port=port_after, to_port=31000, state=8)])]
    (tmp_path / "wire.jsonl").write_text("".join(json.dumps(r) + "\n" for r in wire))
    looks = [dict(when="before", boot="b1", pids=["7"]), dict(when="after", boot=boot_after, pids=list(pid_after))]
    (tmp_path / "machine.jsonl").write_text("".join(json.dumps(r) + "\n" for r in looks))
    return tmp_path


def test_a_round_that_went_on(tmp_path):
    said, notes, _ = judge.verdict(made(tmp_path))
    assert said == "WENT ON", notes
    assert judge.main([str(tmp_path)]) == 0


@pytest.mark.parametrize("change, point", [
    (dict(again=[" w0", " w1", " x2"]), "4. nothing missing: False"),
    (dict(boot_after="b2"), "2. the same start of the machine and of its program: False"),
    (dict(pid_after=("8",)), "2. the same start of the machine and of its program: False"),
    (dict(port_after=40001), "1. one connection to the end mark: False"),
    (dict(extra_pause=10), "3. no gap beyond the silence: False"),
    (dict(silence=0, extra_pause=10), "3. no gap beyond the silence: False"),
    (dict(silence=S // 2, extra_pause=10, extra=S), "3. no gap beyond the silence: False"),
], ids=["a word is not the same", "another boot", "another program", "another connection", "a pause elsewhere",
        "a pause elsewhere and none across the crash", "the longest pause is not across the crash, and under the bound"])
def test_each_point_can_fail(tmp_path, change, point):
    said, notes, _ = judge.verdict(made(tmp_path, **change))
    assert said == "NOT AS EXPECTED" and point in notes[int(point[0]) - 1], notes
    assert judge.main([str(tmp_path)]) == 1


def test_the_control_stops_and_that_is_what_it_has_to_do(tmp_path):
    folder = made(tmp_path, takeover=False, end=False, boot_after="b2", pid_after=("9",))
    said, notes, _ = judge.verdict(folder)
    assert said == "STOPPED", notes
    assert judge.main([str(folder)]) == 0


def test_a_control_that_went_on_is_not_what_it_has_to_do(tmp_path):
    said, _, _ = judge.verdict(made(tmp_path, takeover=False))
    assert said == "WENT ON"
    assert judge.main([str(tmp_path)]) == 1


def test_our_round_that_stopped_fails(tmp_path):
    said, _, _ = judge.verdict(made(tmp_path, end=False))
    assert said == "STOPPED"
    assert judge.main([str(tmp_path)]) == 1


def test_no_order_is_no_result(tmp_path):
    folder = made(tmp_path)
    (folder / "crash.json").write_text("")
    assert judge.main([str(folder)]) == 2


@pytest.mark.parametrize("chunked", [True, False])
def test_the_stream_is_read_with_and_without_chunks(chunked):
    said, ended = judge.events(stream([" a", " b"], chunked=chunked))
    assert ended and judge.text(said) == " a b"


def test_a_packed_answer_is_read_as_it_came(tmp_path):
    raw = stream([" a", " b"])
    (tmp_path / "first.bin.gz").write_bytes(__import__("gzip").compress(raw))
    assert judge.received(tmp_path, "first") == raw and judge.received(tmp_path, "second") == b""


def test_a_stream_cut_in_the_middle_has_no_end_mark():
    raw = stream([" a", " b"])
    said, ended = judge.events(raw[: len(raw) - 30])
    assert not ended and judge.text(said).startswith(" a")


def test_the_trial_says_whether_two_answers_are_the_same(tmp_path):
    for name, texts in (("first", [" a", " b"]), ("second", [" a", " b"])):
        (tmp_path / f"{name}.bin").write_bytes(stream(texts))
    rows = [dict(answer=n, t_ns=t * S, size=1) for n in ("first", "second") for t in (1, 2)]
    (tmp_path / "pieces.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert judge.main(["--trial", str(tmp_path)]) == 0
    (tmp_path / "second.bin").write_bytes(stream([" a", " c"]))
    assert judge.main(["--trial", str(tmp_path)]) == 1


# ---- The second plan (PLAN-2.md): the moment of the crash is the panic line as the console showed it, and the silence lasts
# from the last piece before it to the first piece from which on the pieces come at the trial's pace again.

def made2(tmp_path, delays, plan=2, panic=True, takeover=True, before=4):
    """`delays`: the pause before each piece after the panic, in s; then twenty more pieces at a tenth of a second."""
    folder = made(tmp_path, takeover=takeover, words=before, crash_after=before)
    meta = json.loads((folder / "meta.json").read_text())
    if plan:
        meta["plan"] = plan
    (folder / "meta.json").write_text(json.dumps(meta) + "\n")
    rows = [json.loads(line) for line in (folder / "pieces.jsonl").read_text().splitlines()]
    answer = [r for r in rows if r.get("answer") == "answer" and "t_ns" in r]
    t = answer[-1]["t_ns"]
    panic_ns = t + S // 50
    texts = [f" w{i}" for i in range(before + len(delays) + 20)]
    for d in [*delays, *[0.1] * 20]:
        t += int(d * S)
        answer.append(dict(answer="answer", t_ns=t, size=10))
    asked = [r for r in rows if r.get("answer") == "answer" and "asked_ns" in r]
    rest = [dict(answer="answer", end_ns=t + 1, ended=True, error=None),
            dict(answer="again", asked_ns=t + 5 * S), dict(answer="again", t_ns=t + 6 * S, size=10)]
    (folder / "pieces.jsonl").write_text("".join(json.dumps(r) + "\n" for r in [*asked, *answer, *rest]))
    (folder / "answer.bin").write_bytes(stream(texts))
    (folder / "again.bin").write_bytes(stream(texts))
    crash = [json.loads(line) for line in (folder / "crash.json").read_text().splitlines()]
    crash[0]["order_ns"] = panic_ns - S // 2
    if panic:
        crash.append(dict(panic_ns=panic_ns))
    (folder / "crash.json").write_text("".join(json.dumps(r) + "\n" for r in crash))
    return folder


def test_a_silence_in_two_parts_is_one_silence_by_the_second_plan(tmp_path):
    # As in the first round of plan 1: one lone piece after 4.9 s, then 2.1 s more, then the trial's pace.
    said, notes, _ = judge.verdict(made2(tmp_path, [4.882, 2.075]))
    assert said == "WENT ON", notes
    assert any("the silence 6.9" in note for note in notes), notes


def test_the_same_round_by_the_first_plan_has_a_gap(tmp_path):
    said, notes, _ = judge.verdict(made2(tmp_path, [4.882, 2.075], plan=None))
    assert said == "NOT AS EXPECTED" and "3. no gap beyond the silence: False" in notes[2], notes


def test_a_long_pause_once_the_pace_is_back_is_a_gap(tmp_path):
    delays = [3.0, *[0.1] * 12, 2.5]
    said, notes, _ = judge.verdict(made2(tmp_path, delays))
    assert said == "NOT AS EXPECTED" and "3. no gap beyond the silence: False" in notes[2], notes


def test_a_slow_pace_after_the_crash_is_part_of_the_silence_until_the_pace_is_back(tmp_path):
    # Thirty pieces 0.6 s apart are slower than the trial's pace, so the silence lasts until the twenty at the end.
    said, notes, _ = judge.verdict(made2(tmp_path, [3.0, *[0.6] * 30]))
    assert said == "WENT ON" and any("the silence 21.0" in note for note in notes), notes


def test_a_pace_that_never_comes_back_is_a_gap(tmp_path):
    folder = made2(tmp_path, [3.0, *[0.6] * 30])
    rows = [json.loads(line) for line in (folder / "pieces.jsonl").read_text().splitlines()]
    answer = [r for r in rows if r.get("answer") == "answer" and "t_ns" in r]
    for i, row in enumerate(answer[-20:]):  # the twenty at the end come slowly too
        row["t_ns"] += (i + 1) * S // 2
    (folder / "pieces.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    said, notes, _ = judge.verdict(folder)
    assert said == "NOT AS EXPECTED" and "3. no gap beyond the silence: False" in notes[2], notes


def test_without_the_panic_line_the_second_plan_has_no_result(tmp_path):
    folder = made2(tmp_path, [3.0], panic=False)
    assert judge.main([str(folder)]) == 2


def test_the_control_by_the_second_plan_stops(tmp_path):
    folder = made(tmp_path, takeover=False, end=False, boot_after="b2", pid_after=("9",))
    meta = json.loads((folder / "meta.json").read_text())
    (folder / "meta.json").write_text(json.dumps(dict(meta, plan=2)) + "\n")
    rows = [json.loads(line) for line in (folder / "crash.json").read_text().splitlines()]
    (folder / "crash.json").write_text("".join(json.dumps(r) + "\n" for r in [*rows, dict(panic_ns=rows[0]["order_ns"] + S // 2)]))
    said, notes, _ = judge.verdict(folder)
    assert said == "STOPPED", notes
    assert judge.main([str(folder)]) == 0
