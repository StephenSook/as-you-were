# SPDX-License-Identifier: Apache-2.0
"""The judge of elsewhere.py against output that is made up here: a good round, and the same with one thing wrong."""
import copy
import hashlib
import json
from pathlib import Path
import sys
import zlib

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import elsewhere  # noqa: E402

M, S = "0123abcd", 1_000_000_000
CRASH = 1000 * S
OLD, NEW = "linux-before", "linux-after"


def lines(*parts):
    """Lines of the machine's disk: (how many, by which start of it)."""
    out, number = [], 0
    for count, boot in parts:
        for _ in range(count):
            number += 1
            text = f"{number} {boot} {1700000000 + number / 5:.3f}"
            out.append(f"{text} {zlib.crc32(text.encode()):08x}")
    return "\n".join(out) + "\n"


def answer(second, count, line, boot="guest-1", run="a"):
    return dict(ns=int(second * S), asked=int(second * S) - 1000, answer=dict(q=count, count=count, boot=boot, run=run, line=line))


def good():
    """The machine moves at 980 s, the target crashes at 1000 s, its worker runs again at 1040 s and ends the machine at 1045 s."""
    def target(at):
        has = [dict(pid=70, began=12.0, used=1 + (at - 1020) / 10)] if at < 1045 else []
        return dict(ns=int(at * S), boot=NEW, up=at - 1005, worker=35.0 if at >= 1040 else None, monitors=has)

    def source(at):
        return dict(ns=int(at * S), boot="other", up=at, worker=5.0, monitors=[dict(pid=9, began=1001.5, used=at / 10)] if at > 1002 else [])

    halves = [990 + n / 2 for n in range(230)]
    caller = [answer(900 + n / 10, n + 1, n // 2 + 10) for n in range(1000)]
    caller += [dict(ns=int((1000 + n) * S), error="TimeoutError: timed out") for n in range(3)]
    caller += [answer(1003 + n / 10, 801 + n, 410 + n // 2) for n in range(1020)]
    return dict(
        meta=dict(machine=M, load_before=[3.0, 2, 1], load_after=[4.0, 3, 2],
                  source=dict(worker="worker-1", control="control-1", boot="other"),
                  target=dict(worker="worker-2", control="control-2", boot=OLD)),
        tries=[dict(number=1, began=980 * S, seen=dict(runs=True), back=1, answer="the worker the machine moved to runs it", unheard=True)],
        crash=dict(asked_ns=str(CRASH), panic="sysrq triggered crash"),
        back=dict(asked=1001 * S, answered=1007 * S, code=0, answer="{}"),
        to=[target(at) for at in halves if at >= 1020],
        **{"from": [source(at) for at in halves]},
        said=dict(boot=NEW, steps=[f"[  12.1] machine {M} goes on"], ended="",
                  journal=[f"[  40.2] virtax-worker: a machine that came back here is another worker's since: it is ended here id={M}"]),
        caller=caller,
        end=dict(ns=1105 * S, machine=dict(on="worker-1", phase="running"), nodes={}),
        **{"lines-running": lines((900, "guest-1")), "lines-started": lines((900, "guest-1"), (12, "guest-2")),
           "kernel": "[    1.0] EXT4-fs (vda): mounted filesystem\n", "faults": ""})


def names(files):
    return {name for name, _ in elsewhere.judge(files)[0]}


def test_a_good_round_has_no_fault():
    faults, notes = elsewhere.judge(good())
    assert faults == []
    assert any("went on with the machine as it was when it moved" in note for note in notes)
    assert any("last seen on the target 44.5 s after the crash" in note for note in notes)


def stays(files, used=lambda at: 5.0):
    for one in files["to"]:
        one["monitors"] = [dict(pid=70, began=12.0, used=used(one["ns"] / S))]


def disk(files, running, started=None):
    files["lines-running"] = running
    files["lines-started"] = started or running + lines((912, "x")).splitlines()[-1] + "\n"


def swap(said, at, line):
    return "\n".join(line if n == at else old for n, old in enumerate(said.splitlines(), 1)) + "\n"


def again(files):
    files["to"][-1]["monitors"] = []
    files["to"][-100]["monitors"] = [dict(pid=99, began=60.0, used=0.1)]


def in_turn(files):
    for n, one in enumerate(files["caller"]):
        if one["ns"] > 1080 * S and n % 2:
            one["answer"]["run"] = "b"


def quiet(files):
    files["caller"] = [one for one in files["caller"] if one["ns"] < 1080 * S]


def first_server(files, monitors):
    for one in files["from"]:
        one["monitors"] = monitors(one["ns"] / S)


WRONG = {
    "it runs on both servers": (lambda f: stays(f, lambda at: at / 10), {"two_run"}),
    "its monitor stays and does nothing": (stays, {"monitor_left"}),
    "the target's worker starts it again": (again, {"started_on_target"}),
    "the target's worker is silent about it": (lambda f: f["said"].update(journal=[f"id={M} something else"]), {"no_reason_told"}),
    "the first server has two of it": (
        lambda f: first_server(f, lambda at: [dict(pid=n, began=n, used=at) for n in (1, 2)]), {"not_running_once"}),
    "the first server has none of it": (lambda f: first_server(f, lambda at: []), {"not_running_once"}),
    "it stands still on the first server": (
        lambda f: first_server(f, lambda at: [dict(pid=1, began=1, used=7.0)]), {"not_running_once"}),
    "virtax has it on the target": (lambda f: f["end"]["machine"].update(on="worker-2"), {"wrong_owner"}),
    "virtax has it stopped": (lambda f: f["end"]["machine"].update(phase="stopped"), {"wrong_owner"}),
    "it does not answer at the end": (quiet, {"silent"}),
    "two of it answer in turn": (in_turn, {"two_answer"}),
    "it counts backwards": (lambda f: f["caller"][-30]["answer"].update(count=3), {"two_answer"}),
    "a line of its disk is damaged": (
        lambda f: disk(f, swap(f["lines-running"], 700, "700 guest-1 1700000140.000 00000000"), f["lines-started"]), {"disk_damaged"}),
    "a line of its disk is there twice": (
        lambda f: disk(f, swap(f["lines-running"], 700, f["lines-running"].splitlines()[698]), f["lines-started"]), {"written_by_both"}),
    "an earlier start of it wrote again": (
        lambda f: disk(f, lines((500, "guest-1"), (100, "guest-2"), (300, "guest-1")),
                       lines((500, "guest-1"), (100, "guest-2"), (300, "guest-1"), (9, "guest-3"))), {"written_by_both"}),
    "a line from before the move is gone": (
        lambda f: disk(f, lines((300, "guest-1"), (90, "guest-2")), lines((300, "guest-1"), (90, "guest-2"), (9, "guest-3"))),
        {"confirmed_lost"}),
    "the disk alone has less": (lambda f: f.update({"lines-started": lines((850, "guest-1"), (70, "guest-2"))}), {"disk_damaged"}),
    "its Linux found the disk damaged": (
        lambda f: f.update(kernel="[  50.0] EXT4-fs error (device vda): bad block\n"), {"disk_damaged"}),
}


@pytest.mark.parametrize("case", WRONG)
def test_each_fault_is_named(case):
    files = good()
    spoil, wanted = WRONG[case]
    spoil(files)
    assert names(files) == wanted


def test_a_line_of_a_start_from_the_disk_is_no_fault():
    """virtax may start it from its disk on the first server: then another Linux writes behind the lines of the old one."""
    files = good()
    for one in files["caller"]:
        if one["ns"] > 1003 * S:
            one["answer"].update(boot="guest-2", run="c", count=one["answer"]["count"] - 800)
    disk(files, lines((420, "guest-1"), (480, "guest-2")), lines((420, "guest-1"), (480, "guest-2"), (9, "guest-3")))
    faults, notes = elsewhere.judge(files)
    assert faults == []
    assert any("a start of it from its disk" in note for note in notes)


def no_steps(files):
    files["said"]["steps"] = [f"machine {M} does NOT go on: a page is missing"]


def gap(files):
    files["to"] = [one for one in files["to"] if not 1060 * S < one["ns"] < 1070 * S]


NOTHING_SHOWN = {
    "the control nodes had heard": lambda f: f["tries"][-1].update(unheard=False),
    "no move at all": lambda f: f.update(tries=[]),
    "virtax did not give it back": lambda f: f["back"].update(code=1),
    "no crash": lambda f: f["said"].update(boot=OLD),
    "no panic seen": lambda f: f["crash"].update(panic=""),
    "it did not come back on the target": no_steps,
    "the worker did not run again": lambda f: [one.update(worker=None) for one in f["to"]],
    "the target crashed once more": lambda f: f["to"][-1].update(boot="a third"),
    "not watched for long enough": lambda f: f.update(to=[one for one in f["to"] if one["ns"] < 1080 * S]),
    "not watched all the time": gap,
}


@pytest.mark.parametrize("case", NOTHING_SHOWN)
def test_a_round_that_did_not_get_there_shows_nothing(case):
    files = good()
    NOTHING_SHOWN[case](files)
    with pytest.raises(elsewhere.Incomplete):
        elsewhere.judge(files)


def written(folder, files):
    for name in elsewhere.FILES:
        stem, kind = name.rsplit(".", 1)
        what = files[stem]
        if kind == "json":
            what = json.dumps(what)
        elif kind == "jsonl":
            what = "".join(json.dumps(one) + "\n" for one in what)
        (folder / name).write_text(what)
    seal(folder)
    return folder


def seal(folder):
    sums = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted(folder.iterdir()) if p.name != "SHA256SUMS")
    (folder / "SHA256SUMS").write_text(sums)


def test_what_check_says_of_a_folder(tmp_path, capsys):
    def says(name, files, change=lambda folder: None):
        folder = tmp_path / name
        folder.mkdir()
        written(folder, files)
        change(folder)
        code = elsewhere.check(folder)
        return code, capsys.readouterr().out

    code, out = says("good", good())
    assert (code, out.split("\n")[0]) == (0, "PASS good"), out
    bad = good()
    stays(bad, lambda at: at / 10)
    bad["end"]["machine"]["on"] = "worker-2"
    code, out = says("bad", bad)
    assert (code, out.split("\n")[0]) == (1, "FAIL bad: two_run wrong_owner")
    code, out = says("changed", good(), lambda folder: (folder / "kernel.txt").write_text("nothing\n"))
    assert code == 2 and "kernel.txt was changed" in out
    code, out = says("missing", good(), lambda folder: ((folder / "to.jsonl").unlink(), seal(folder)))
    assert code == 2 and out.startswith("INCOMPLETE")
    broke = good()
    code, out = says("broke", broke, lambda folder: ((folder / "broke_off.txt").write_text("the disk is not ready\n"), seal(folder)))
    assert code == 2 and "the disk is not ready" in out
    died = dict(good(), faults="KVM internal error\n")
    code, out = says("died", died)
    assert code == 3 and out.startswith("INVALID")


def test_the_made_up_round_is_not_shared():
    one = good()
    kept = copy.deepcopy(one)
    stays(good())
    assert one == kept
