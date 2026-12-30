"""Does the judge of guilty.sh see what is wrong? It gets a run that is right, and the same one with one thing changed."""
import json
from pathlib import Path
import subprocess
import sys

import pytest

JUDGE = Path(__file__).resolve().parent / "next/guilty/judge.py"
BEGUN, ENDED = 1000, 1300
CRASHES = 1060, 1130, 1200


def heard(last=ENDED, boots=("one",), silences=CRASHES, ended=None, answered=6000):
    rows = [dict(kind=kind, silent_from=at, seconds=2.5) for at in silences for kind in ("tell", "ask")]
    for kind, more in (("tell", {}), ("ask", dict(asked=6000))):
        rows.append(dict(kind=kind, boots=list(boots), answered=answered, out_of_order=0, ended=ended, last=last, **more))
    return rows


# What the machine to blame says: it goes on after two crashes, and the third is the last that anybody hears of it.
DOWN = heard(last=CRASHES[-1] - 0.1, silences=CRASHES[:2], answered=4000)


def spread(files, *crashes):
    """The same run with the crashes at other times, also for those outside."""
    for name in ("asks", "other-1", "other-2"):
        down = files[f"heard-{name}.jsonl"] is DOWN
        files[f"heard-{name}.jsonl"] = heard(last=crashes[-1], silences=crashes[:2], answered=4000) if down else heard(
            last=crashes[-1] + 100, silences=crashes)
    files["crashes.jsonl"] = [row | dict(utc=at) for row, at in zip(files["crashes.jsonl"], crashes)]
    return files | {"ended": str(crashes[-1] + 100)}


def run(kind="machine"):
    down = kind == "machine"
    words = {"machine": "a call of a machine", "interrupt": "an interrupt that came while a machine was at work"}[kind]
    panic = f"[   99.0] Kernel panic - not syncing: planted by a test: {words}\n[    0.0] Linux version 7.0\n"
    waiting = "this server crashed 3 times in 10 minutes while it was at work for this machine. It stays down until somebody"
    files = {"begun": str(BEGUN), "ended": str(ENDED), "console.txt": panic * 3, "status.txt": f"planted by a test: {words}"}
    files["crashes.jsonl"] = [dict(utc=at, boot=str(at), machine="mch_asks" if down else None) for at in CRASHES]
    for name in ("asks", "other-1", "other-2"):
        files[name] = f"mch_{name} 4000\n"
        files[f"{name}.json"] = dict(id=f"mch_{name}", phase="running", waiting=None)
        files[f"heard-{name}.jsonl"] = heard()
    if down:
        files["asks.json"]["waiting"] = waiting
        files["heard-asks.jsonl"] = DOWN
    return files


def judged(tmp_path, kind, files):
    for name, what in files.items():
        if isinstance(what, list):
            what = "".join(json.dumps(row) + "\n" for row in what)
        elif isinstance(what, dict):
            what = json.dumps(what)
        (tmp_path / name).write_text(what)
    done = subprocess.run([sys.executable, "-I", JUDGE, kind, tmp_path], capture_output=True, text=True, timeout=30)
    assert (done.returncode == 0) == (done.stdout == "as it has to be\n"), done.stderr
    return done.stdout


@pytest.mark.parametrize("kind", ["machine", "interrupt"])
def test_a_run_that_is_right(tmp_path, kind):
    assert judged(tmp_path, kind, run(kind)) == "as it has to be\n"


def test_one_kind_is_not_the_other(tmp_path):
    assert "WRONG" in judged(tmp_path, "interrupt", run("machine"))


@pytest.mark.parametrize("name, what, why", [
    ("heard-asks.jsonl", heard(), "asks: tell: the last word of it came at 1300"),
    # Nobody ever heard a word of the machine to blame.
    ("heard-asks.jsonl", [dict(kind=kind, boots=[], answered=0, asked=6000, out_of_order=0, ended=None, last=None)
                          for kind in ("tell", "ask")], "asks: tell: nothing was heard of it"),
    ("heard-asks.jsonl", heard(last=CRASHES[0], silences=[]), "asks: tell: there was no silence at the crash at 1060, or it did not go on after it"),
    ("heard-asks.jsonl", heard(last=CRASHES[1], silences=CRASHES[:1]), "asks: ask: there was no silence at the crash at 1130, or it did not go on after it"),
    ("heard-asks.jsonl", heard(last=CRASHES[2] - 40, silences=CRASHES[:2]), "asks: ask: the last word of it came at 1160"),
    ("heard-asks.jsonl", heard(last=CRASHES[2], silences=CRASHES[:2], boots=("one", "two")), "asks: tell: it was started 2 times"),
    ("asks.json", dict(phase="running", waiting=None), "asks: vx says no such reason"),
    ("asks.json", dict(phase="running", waiting="its tap is not there"), "asks: vx says no such reason"),
    ("heard-other-1.jsonl", heard(last=CRASHES[-1]), "other-1: tell: the last word of it came at 1200"),
    ("heard-other-1.jsonl", heard(ended="the connection was closed"), "other-1: ask: the connection ended"),
    ("heard-other-2.jsonl", heard(boots=("one", "two")), "other-2: tell: it was started 2 times"),
    ("heard-other-2.jsonl", heard(silences=CRASHES[:2]), "other-2: tell: there was no silence at the crash at 1200"),
    ("heard-other-2.jsonl", heard(answered=5999), "other-2: ask: 5999 answers to 6000"),
    ("heard-other-2.jsonl", [], "other-2: tell: nothing was heard of it"),
    ("other-2.json", dict(phase="running", waiting="this server crashed 3 times"), "other-2: vx says"),
    ("other-2.json", dict(phase="stopped", waiting=None), "other-2: vx says stopped"),
    ("crashes.jsonl", run()["crashes.jsonl"][:2], "2 crashes of different"),
    ("crashes.jsonl", [dict(row, boot="1") for row in run()["crashes.jsonl"]], "3 crashes of different"),
    ("crashes.jsonl", run("interrupt")["crashes.jsonl"], "to blame are [None"),
    ("console.txt", run()["console.txt"] + "[    0.0] Linux version 7.0\n", "4 Linuxes started"),
    ("console.txt", run()["console.txt"].replace("a call of a machine", "something else", 1), "the server died 3 times"),
    ("status.txt", "the last crash: it went on", "raise status does not say"),
    ("ended", "", "it cannot be judged"),
])
def test_what_is_wrong_is_seen(tmp_path, name, what, why):
    assert why in judged(tmp_path, "machine", run() | {name: what})


def test_an_interrupt_that_keeps_a_machine_down_is_wrong(tmp_path):
    files = run("interrupt") | {"asks.json": run()["asks.json"], "heard-asks.jsonl": heard(last=CRASHES[-1])}
    assert "asks: vx says running" in judged(tmp_path, "interrupt", files)


@pytest.mark.parametrize("kind", ["machine", "interrupt"])
def test_three_crashes_have_to_come_within_ten_minutes(tmp_path, kind):
    assert judged(tmp_path, kind, spread(run(kind), 1060, 1360, 1660)) == "as it has to be\n"
    assert "WRONG: the three crashes took 800 s" in judged(tmp_path, kind, spread(run(kind), 1060, 1460, 1860))


def test_a_crash_that_is_older_than_the_run_is_none_of_it(tmp_path):
    assert "a crash at 900, and the run is from 1000" in judged(tmp_path, "machine", spread(run(), 900, 1130, 1200))
