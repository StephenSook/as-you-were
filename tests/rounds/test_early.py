# SPDX-License-Identifier: Apache-2.0
"""A Linux that was told to crash still answers for some ms. Here answers of after the crash are put into that time, in copies of the
counted crashes of the real server, and both judges are asked. docs/PLANTED.md has the numbers of all such copies."""
import json
from pathlib import Path
import shutil
from types import SimpleNamespace

import pytest

from judge import Round, report
import record

RESULTS = Path(__file__).resolve().parents[2] / "results"
CRASHES = [path.relative_to(RESULTS).as_posix() for name in ("rented-2", "rented-3") for path in sorted((RESULTS / name).glob("*/judged/*-panic"))]
ASKED, SAID, TCP, EVENTS = "caller.jsonl", "guest.jsonl", "tcp.jsonl", "events.jsonl"
PASS = "PASS", "crash_survived"


@pytest.fixture(params=CRASHES, ids=[name.split("/")[1] for name in CRASHES])
def crash(request, tmp_path, checker):
    """One counted crash, what is in its files, and what both judges say of a copy in which some of them are others."""
    source, packed = RESULTS / request.param, tmp_path / "run-as-it-is"
    record.pack(source, packed, checker)

    def judged(**other):
        raw, copy = tmp_path / "raw", tmp_path / "packed"
        for here, there in (source, raw), (packed, copy):
            shutil.copytree(here, there)
        for name, rows in other.items():
            data = "".join(json.dumps(row) + "\n" for row in rows)
            for path in raw / f"{name}.jsonl", copy / record.RAW[f"{name}.jsonl"]:
                path.write_text(data)
        record.seal(copy)
        found = [(said["verdict"], said["reasons"][0]) for said in (report(raw), record.go(checker, copy))]
        shutil.rmtree(raw)
        shutil.rmtree(copy)
        assert found[0] == found[1]
        return found[0]
    files, r = {name: record.rows(source / name) for name in (ASKED, SAID, TCP, EVENTS)}, Round(source)
    order = r.steps["panic"]["asked_ms"]
    return SimpleNamespace(judged=judged, files=files, round=r, order=order,
                           late=[n for n, a in enumerate(files[SAID]) if a["t_ms"] > order + 20])


def at(row, ms):
    return dict(row, t_ms=ms)


def test_all_six_are_here():
    assert len(CRASHES) == 6


def test_one_early_answer(crash):
    """The first one that came later than 20 ms after the order is of the dying Linux, and nothing stands on it. All others are missed."""
    assert crash.judged() == PASS
    first, *others = crash.late
    asked = crash.files[ASKED]
    for n in first, next(n for n in others if asked[n]["op"] == "challenge"), others[len(others) // 2], others[-1]:
        early = [at(a, crash.order + 20) if i == n else a for i, a in enumerate(crash.files[SAID])]
        assert crash.judged(guest=early) == (PASS if n == first else ("FAIL", "times_disagree"))
    assert crash.files[SAID][first]["t_ms"] < crash.round.steps["panic"]["seen_ms"]


def test_all_answers_are_early(crash):
    """Each in its order, and no time goes back. Only when they came speaks against it."""
    rows, late = crash.files, {n: i for i, n in enumerate(crash.late)}
    begin = max(crash.order, rows[SAID][crash.late[0] - 1]["t_ms"])

    def when(n):
        return begin + (crash.order + 40 - begin) * late[n] // len(late)
    assert crash.judged(caller=[at(m, when(i)) if i in late else m for i, m in enumerate(rows[ASKED])],
                        guest=[at(a, when(i)) if i in late else a for i, a in enumerate(rows[SAID])],
                        tcp=[at(t, when(t["count"] - 1)) if t["count"] - 1 in late else t for t in rows[TCP]]) == ("INCOMPLETE", "no_reply_after_crash")


def test_only_an_early_answer_is_left(crash):
    rows, n = crash.files, crash.late[0]
    then = max(crash.order + 20, rows[SAID][n - 1]["t_ms"])
    left = dict(caller=[*rows[ASKED][:n], at(rows[ASKED][n], then)], guest=[*rows[SAID][:n], at(rows[SAID][n], then)],
                tcp=[at(t, then) if t["count"] == n + 1 else t for t in rows[TCP] if t["count"] <= n + 1])
    assert crash.judged(**left)[0] == "FAIL"
    left["caller"].append(at(rows[ASKED][n + 1], then))  # The caller asked on, and nothing came.
    assert crash.judged(**left)[0] == "FAIL"


def test_an_early_look_over_a_new_connection_is_dated_by_what_it_found(crash):
    """The judges do not see that its time is wrong. But the file of the machine has every number of after the crash in it by then."""
    events, r = crash.files[EVENTS], crash.round
    look, = [e for e in events if e["step"] == "inspection"]
    assert r.files.index(look["data"]["devices"]["kept"]) == len(r.answers)

    def early(data):
        rows = sorted([dict(at(e, crash.order + 20), data=data) if e is look else e for e in events], key=lambda e: e["t_ms"])
        return crash.judged(events=[dict(e, line=i) for i, e in enumerate(rows, 1)])
    assert early(look["data"]) == PASS
    then = r.files[sum(a["t_ms"] <= crash.order + 20 for a in r.answers)]
    assert early(dict(look["data"], devices=dict(look["data"]["devices"], kept=then))) == ("FAIL", "disk_lost_writes")
