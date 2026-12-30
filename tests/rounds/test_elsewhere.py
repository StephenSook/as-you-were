# SPDX-License-Identifier: Apache-2.0
"""The judge of elsewhere.py against output that is made up here: a good round, and the same with one thing wrong."""
import copy
import hashlib
import json
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import time
from types import SimpleNamespace
import zlib

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import elsewhere  # noqa: E402

M, S = "0123abcd", 1_000_000_000
CRASH = 1000 * S
OLD, NEW = "linux-before", "linux-after"


def line(number, boot, late=0.0):
    text = f"{number} {boot} {1700000000 + number / 5 + late:.3f}"
    return f"{text} {zlib.crc32(text.encode()):08x}"


def lines(*parts):
    """Lines of the machine's disk: (how many, by which start of it)."""
    out = []
    for count, boot in parts:
        out += [line(len(out) + n, boot) for n in range(1, count + 1)]
    return "\n".join(out) + "\n"


def answer(second, count, number, boot="guest-1", run="a", late=0.0):
    mark = line(number, boot, late).split(" ")[-1]
    return dict(ns=int(second * S), asked=int(second * S) - 1000,
                answer=dict(q=count, count=count, boot=boot, run=run, line=number, mark=mark))


def good():
    """The machine moves at 980 s, the target crashes at 1000 s, its worker runs again at 1040 s and ends the machine at 1045 s."""
    def target(at):
        has = [dict(pid=70, began=12.0, used=1 + (at - 1020) / 10)] if at < 1045 else []
        return dict(ns=int(at * S), boot=NEW, up=at - 1005, worker=35.0 if at >= 1040 else None, monitors=has)

    def source(at):
        return dict(ns=int(at * S), boot="other", up=at, worker=5.0, monitors=[dict(pid=9, began=1001.5, used=at / 10)] if at > 1002 else [])

    halves = [990 + n / 2 for n in range(230)]
    # From 980 s on the target's machine writes its own lines, with other times in them than those of the first server later.
    caller = [answer(900 + n / 10, n + 1, n // 2 + 10, late=0.1 if n >= 800 else 0.0) for n in range(1000)]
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
        said=dict(boot=NEW, steps=[f"raise-next:   1230 ms machine {M} goes on"], ended="",
                  own=[line(number, "guest-1", 0.1) for number in range(480, 540)],
                  journal=[f"[  40.2] virtax-worker: a machine that came back here is another worker's since: it is ended here id={M}"]),
        caller=caller,
        end=dict(ns=1105 * S, machine=dict(on="worker-1", phase="running"), nodes={}),
        reads=dict(running=1106 * S, started=1125 * S),
        **{"lines-running": lines((930, "guest-1")), "lines-started": lines((940, "guest-1"), (12, "guest-2")),
           "kernel": "[    1.0] EXT4-fs (vda): mounted filesystem\n", "faults": ""})


def cut():
    """The same with the target's cable out: from the crash until the machine had answered on the first server for 12 s."""
    files = good()
    files["meta"]["cut"] = True
    files["crash"].update(cable_out_ns=int(1000.5 * S), cable_in_ns=1020 * S)
    return files


def names(files):
    return {name for name, _ in elsewhere.judge(files)[0]}


def test_a_good_round_has_no_fault():
    faults, notes = elsewhere.judge(good())
    assert faults == []
    assert any("went on with the machine as it was when it moved" in note for note in notes)
    assert any("last seen on the target 44.5 s after the crash" in note for note in notes)
    # Its Linux began at 1005 s. It wrote that the machine went on after 1.23 s, and at 40.2 s that it ended it.
    assert any("went on 6.2 s after the order to crash and was ended at 45.2 s" in note and "two for at most 39.0 s" in note for note in notes)
    assert any(note.startswith("28 lines") and "0 of them are on the machine's disk" in note for note in notes)


def test_a_good_round_with_the_cable_out_has_no_fault():
    faults, notes = elsewhere.judge(cut())
    assert faults == []
    assert any("no network from 0.5 to 20.0 s: with it again, its machine was there for 25.2 s" in note for note in notes)


def test_without_a_line_that_was_heard_outside_nothing_is_said_of_the_drive():
    files = good()
    files["said"]["own"] = [line(number, "guest-1", 0.1) for number in range(520, 540)]
    faults, notes = elsewhere.judge(files)
    assert faults == [] and any("could not be read from that server's drive" in note for note in notes)


@pytest.mark.parametrize("change", [
    dict(cable_out_ns=999 * S), dict(cable_out_ns=1002 * S), dict(cable_in_ns=1010 * S), dict(cable_in_ns=1041 * S)])
def test_a_cable_that_was_not_out_all_the_time_shows_nothing(change):
    files = cut()
    files["crash"].update(change)
    with pytest.raises(elsewhere.Incomplete, match="cable"):
        elsewhere.judge(files)


def stays(files, used=lambda at: 5.0):
    for one in files["to"]:
        one["monitors"] = [dict(pid=70, began=12.0, used=used(one["ns"] / S))]


def disk(files, running, started):
    files["lines-running"], files["lines-started"] = running, started


def both(files, at, instead):
    disk(files, swap(files["lines-running"], at, instead), swap(files["lines-started"], at, instead))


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


def one_look(files):
    ran = [one for one in files["to"] if one["worker"] is not None]
    for one in ran[1:]:
        one["worker"] = None


def fell(files, which):
    for one in files[which]:
        if one["ns"] > 1070 * S:
            one["worker"] += 60


def longer(files):
    """The machine that goes on tells of a line, and is asked for its lines after that."""
    files["caller"].append(answer(1105.5, 1900, 935))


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
    "it answers in the last seconds only": (
        lambda f: f.update(caller=[one for one in f["caller"] if not 1080 * S < one["ns"] < 1100 * S]), {"silent"}),
    "two of it answer in turn": (in_turn, {"two_answer"}),
    "it counts backwards": (lambda f: f["caller"][-30]["answer"].update(count=3), {"two_answer"}),
    "a line of its disk is damaged": (lambda f: both(f, 700, "700 guest-1 1700000140.000 00000000"), {"disk_damaged"}),
    "a line of its disk is there twice": (lambda f: both(f, 700, line(699, "guest-1")), {"written_by_both"}),
    "an earlier start of it wrote again": (
        lambda f: disk(f, lines((500, "guest-1"), (100, "guest-2"), (330, "guest-1")),
                       lines((500, "guest-1"), (100, "guest-2"), (330, "guest-1"), (9, "guest-3"))), {"written_by_both"}),
    "a line from before the move is gone": (
        lambda f: disk(f, lines((300, "guest-1"), (630, "guest-2")), lines((300, "guest-1"), (630, "guest-2"), (9, "guest-3"))),
        {"confirmed_lost"}),
    "the lines end before one that it confirmed at the end": (
        lambda f: disk(f, lines((900, "guest-1")), lines((940, "guest-1"), (12, "guest-2"))), {"confirmed_lost"}),
    "it confirmed a line after the watch that is not there": (longer, {"confirmed_lost"}),
    "both readings end where it moved": (
        lambda f: disk(f, lines((410, "guest-1")), lines((410, "guest-1"), (12, "guest-2"))), {"confirmed_lost"}),
    "a line has another time, with the right sum": (lambda f: both(f, 700, line(700, "guest-1", 0.05)), {"confirmed_lost"}),
    "a line has another time after the start from the disk": (
        lambda f: f.update({"lines-started": swap(f["lines-started"], 415, line(415, "guest-1", 0.05))}), {"disk_damaged"}),
    "the target's lines are on the disk": (lambda f: both(f, 700, line(700, "guest-1", 0.1)), {"confirmed_lost"}),
    "what the target's machine wrote after the crash is on the disk": (
        lambda f: both(f, 530, line(530, "guest-1", 0.1)), {"written_by_both"}),
    "the disk alone has less": (
        lambda f: f.update({"lines-started": lines((850, "guest-1"), (90, "guest-2"))}), {"disk_damaged", "confirmed_lost"}),
    "the target's worker is seen in one look only": (one_look, {"worker_fell"}),
    "the target's worker is started once more": (lambda f: fell(f, "to"), {"worker_fell"}),
    "the first server's worker is started once more": (lambda f: fell(f, "from"), {"worker_fell"}),
    "its Linux found the disk damaged": (
        lambda f: f.update(kernel="[  50.0] EXT4-fs error (device vda): bad block\n"), {"disk_damaged"}),
}


@pytest.mark.parametrize("case", WRONG)
def test_each_fault_is_named(case):
    files = good()
    spoil, wanted = WRONG[case]
    spoil(files)
    assert names(files) == wanted


def from_the_disk():
    """virtax may start it from its disk on the first server: then another Linux writes behind the lines of the old one."""
    files = good()
    for one in files["caller"]:
        if one["ns"] > 1003 * S:
            told, number = one["answer"], one["answer"]["line"] + 11
            told.update(boot="guest-2", run="c", count=told["count"] - 800, line=number, mark=line(number, "guest-2").split(" ")[-1])
    disk(files, lines((420, "guest-1"), (520, "guest-2")), lines((420, "guest-1"), (520, "guest-2"), (9, "guest-3")))
    return files


def test_a_line_of_a_start_from_the_disk_is_no_fault():
    faults, notes = elsewhere.judge(from_the_disk())
    assert faults == []
    assert any("a start of it from its disk" in note for note in notes)


def test_only_the_answers_of_the_machine_that_was_given_away_count_as_late():
    """Seen in a round: the round starts the machine once more at its end, and the 23 answers of that start were counted too."""
    files = from_the_disk()
    files["caller"] += [answer(1110 + n / 10, n + 1, 950 + n, boot="guest-3", run="d") for n in range(23)]
    late = "answers that came from the target's machine after it was given away: "
    assert late + "0" in elsewhere.judge(files)[1]
    files["caller"] += [answer(1130 + n / 10, 900 + n, 500 + n) for n in range(2)]
    assert late + "2" in elsewhere.judge(files)[1]


def alone():
    """virtax alone: the target comes back without the machine."""
    files = cut()
    files["meta"]["plain"] = True
    files["said"].update(steps=[], journal=[])
    for one in files["to"]:
        one["monitors"] = []
    return files


def alive(ends_at=None):
    """The target does not crash, it only has no network from 1000.5 to 1020 s, and it has the machine until `ends_at`."""
    files = cut()
    files["meta"]["alive"] = True
    files["crash"]["panic"] = None
    files["said"].update(boot=OLD, steps=[], journal=[f"[ 100.0] virtax-worker: {elsewhere.ENDED[1]} id={M} of an earlier day"])
    files["to"] = [one for one in files["to"] if one["ns"] > 1020 * S]
    for one in files["to"]:
        # That Linux began at 100 s, its worker at 105 s and the machine moved there at 980 s.
        one.update(boot=OLD, up=one["ns"] / S - 100, worker=5.0,
                   monitors=[dict(pid=70, began=880.5, used=one["ns"] / S / 10)] if not ends_at or one["ns"] < ends_at * S else [])
    if ends_at:
        files["said"]["journal"].append(f"[ {ends_at - 100:.1f}] virtax-worker: {elsewhere.ENDED[1]} id={M}")
    else:
        files["said"]["journal"].append(f"[ 921.0] virtax-worker: nothing moved it: {elsewhere.KEPT} id={M}")
    return files


def no_start(files):
    files["reads"]["started"], files["lines-started"] = None, ""
    files["no-start"] = dict(machine=dict(phase="stopped"), journal=[
        f"[ 1.0] virtax-worker: ERROR it waits for its disks: earlier words id={M}",
        f"[ 2.0] virtax-worker: ERROR it waits for its disks: two segments are its Log segment 1 id={M}",
        f"[ 3.0] virtax-worker: INFO tried again later id={M}"])
    return files


def test_virtax_alone_that_does_not_bring_the_machine_back_has_no_fault():
    faults, notes = elsewhere.judge(alone())
    assert faults == []
    assert "the target did not bring it back" in notes and not any("there were two" in note for note in notes)
    # With our build the same output is not a round of this kind.
    files = alone()
    del files["meta"]["plain"]
    with pytest.raises(elsewhere.Incomplete, match="never two"):
        elsewhere.judge(files)


def test_a_target_that_never_crashed():
    faults, notes = elsewhere.judge(alive(1030))
    assert faults == []
    assert any("went on 0.0 s after" in note and "ended at 30.0 s" in note and "two for at most 29.0 s" in note for note in notes), notes
    faults, notes = elsewhere.judge(alive())
    assert {name for name, _ in faults} == {"two_run"}
    assert any("two for at least 97.5 s" in note for note in notes) and any("leaves it running" in note for note in notes), notes
    silent = alive(1030)
    silent["said"]["journal"].pop()
    assert names(silent) == {"no_reason_told"}
    again = alive(1030)
    again["to"][-1]["monitors"] = [dict(pid=99, began=990.0, used=0.1)]
    assert "started_on_target" in names(again)
    crashed = alive()
    crashed["said"]["boot"] = NEW
    with pytest.raises(elsewhere.Incomplete, match="did not stay"):
        elsewhere.judge(crashed)


@pytest.mark.parametrize("round_", [good, cut, alone, alive])
def test_a_disk_that_does_not_start_again_is_a_fault_with_the_reason(round_):
    before = names(round_())
    faults, notes = elsewhere.judge(no_start(round_()))
    assert {name for name, _ in faults} == before | {"not_from_its_disk"}
    why, = (why for name, why in faults if name == "not_from_its_disk")
    assert "two segments are its Log segment 1" in why and "earlier words" not in why and "has it stopped" in why
    assert any("of the 930 lines were heard outside" in note for note in notes)


@pytest.mark.parametrize("line", ["runs, and waits for its disks: boot", "does NOT go on: it ran again, and was ended: x"])
def test_a_machine_ran_on_the_target_also_when_it_was_ended_again(line):
    files = good()
    files["said"]["steps"] = [f"raise-next:   1230 ms machine {M} {line}"]
    faults, notes = elsewhere.judge(files)
    assert faults == elsewhere.judge(good())[0] and any(line in note for note in notes)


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
    "the first server not watched until the target's worker ran": (
        lambda f: f.update({"from": [one for one in f["from"] if one["ns"] < 1030 * S]})),
    "the first server not watched to the end": (
        lambda f: f.update({"from": [one for one in f["from"] if one["ns"] < 1080 * S]})),
    "the first server watched only after the crash": (
        lambda f: f.update({"from": [one for one in f["from"] if one["ns"] > 1010 * S]})),
    "the first server not watched all the time": (
        lambda f: f.update({"from": [one for one in f["from"] if not 1050 * S < one["ns"] < 1060 * S]})),
    "the first server had another Linux": lambda f: f["from"][-1].update(boot="a third"),
    "the machine was given back before the crash": lambda f: f["back"].update(asked=990 * S),
    "the target's worker ran before the machine was given back": lambda f: f["back"].update(answered=1050 * S),
    "its lines were read before the end of the watch": lambda f: f["reads"].update(running=1000 * S),
    "what its Linux said was not read": lambda f: f.update(kernel="\n"),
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
    (folder / "key-scan.json").write_text('{"key_scan": "checked"}')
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
    dead = no_start(good())
    code, out = says("dead", dead, lambda folder: ((folder / "no-start.json").write_text(json.dumps(dead["no-start"])), seal(folder)))
    assert (code, out.split("\n")[0]) == (1, "FAIL dead: not_from_its_disk"), out
    died = dict(good(), faults="KVM internal error\n")
    code, out = says("died", died)
    assert code == 3 and out.startswith("INVALID")


def test_the_machine_tells_the_sum_of_a_line_that_is_on_its_disk(tmp_path):
    """The guest's own program, twice over one disk whose last line was cut off: what it answers is what the judge looks for."""
    (tmp_path / "boot").write_text("guest-1\n")
    (tmp_path / "lines").write_text(lines((3, "guest-0")) + "4 guest-0 17")
    with socket.create_server(("127.0.0.1", 0)) as free:
        port = free.getsockname()[1]
    said = (Path(elsewhere.__file__).parent / "elsewhere_guest.py").read_text()
    for theirs, ours in (("/proc/sys/kernel/random/boot_id", (tmp_path / "boot").as_posix()), ("/lines", (tmp_path / "lines").as_posix()),
                         ('("0.0.0.0", 8080)', f'("127.0.0.1", {port})')):
        assert theirs in said
        said = said.replace(theirs, ours)
    guest = subprocess.Popen([sys.executable, "-I", "-c", said])
    try:
        until = time.monotonic() + 30
        told = {}
        while told.get("line", 0) < 6 and time.monotonic() < until:
            try:
                with socket.create_connection(("127.0.0.1", port), 1) as s, s.makefile("rw") as f:
                    f.write('{"q": 1}\n')
                    f.flush()
                    told = json.loads(f.readline())
            except OSError:
                pass
            time.sleep(0.05)
        there, faults = elsewhere.parsed("lines", (tmp_path / "lines").read_text().rpartition("\n")[0])
    finally:
        guest.kill()
        guest.wait()
    assert told["line"] >= 6 and told["boot"] == "guest-1" and not faults
    assert elsewhere.is_there(told, there)
    assert not elsewhere.is_there(dict(told, mark="00000000"), there)
    assert not elsewhere.is_there(told, there[:told["line"] - 1])


def test_the_made_up_round_is_not_shared():
    one = good()
    kept = copy.deepcopy(one)
    stays(good())
    assert one == kept


def test_a_server_that_goes_on_talking_after_the_end_breaks_nothing(monkeypatch, tmp_path):
    """Seen in a round: what ran on the other server outlived the program that it was asked through."""
    talk = tmp_path / "talk"
    talk.write_text("exec sleep 30 & while kill -0 $!; do echo '{\"n\": 1}'; sleep .1; done")
    monkeypatch.setattr(elsewhere, "reach", lambda server, command: ["bash", "-c", f"setsid bash {talk} & wait"])
    fell = []
    monkeypatch.setattr(elsewhere.threading, "excepthook", fell.append)
    one = elsewhere.Listens("7", "any", path=tmp_path / "said.jsonl")
    assert one.until(lambda said: said["n"] == 1, 5)
    monkeypatch.setattr(one.thread, "join", lambda seconds: None)
    one.close()
    size, heard = (tmp_path / "said.jsonl").stat().st_size, len(one.heard)
    assert one.until(lambda said: len(one.heard) > heard + 2, 5)
    assert not fell and (tmp_path / "said.jsonl").stat().st_size == size


def test_the_way_to_a_server_ends_with_the_program_that_was_asked(monkeypatch, tmp_path):
    """Seen in a round: the ssh below it lived on, so the first server's watch ended 10 s before the other one's."""
    monkeypatch.setattr(elsewhere, "reach", lambda server, command: ["bash", "-c", "(while sleep .1; do echo '{}'; done) & wait"])
    one = elsewhere.Listens("7", "any", path=tmp_path / "said.jsonl")
    assert one.until(lambda said: True, 5)
    began = time.monotonic()
    one.close()
    assert time.monotonic() - began < 3 and not one.thread.is_alive()


def test_both_servers_are_judged_until_the_first_of_the_two_watches_ends():
    files = good()
    files["to"] += [dict(files["to"][-1], ns=files["to"][-1]["ns"] + n * S // 2, up=files["to"][-1]["up"] + n / 2) for n in range(1, 21)]
    faults, _ = elsewhere.judge(files)
    assert not faults
    files["to"][-1]["monitors"] = [dict(pid=99, began=99.0, used=1)]
    assert {name for name, _ in elsewhere.judge(files)[0]} >= {"started_on_target"}


def mutes(tmp_path, nft):
    """What `mute` says, with an `nft` and a `journalctl` that are made up here."""
    for name, does in dict(nft=nft, journalctl=f'echo "{elsewhere.RUNS} id=another"; sleep 0.3; echo "{elsewhere.RUNS} id={M}"; exec sleep 60').items():
        (tmp_path / name).write_text(f"#!/bin/bash\n{does}\n")
        (tmp_path / name).chmod(0o755)
    done = subprocess.run([sys.executable, elsewhere.__file__, "part", "mute", M], capture_output=True, text=True, timeout=30,
                          env=dict(PATH=f"{tmp_path}:/usr/bin:/bin"), check=True)
    return [json.loads(one) for one in done.stdout.splitlines()]


@pytest.mark.parametrize("plain", [True, False])
def test_a_server_of_virtax_alone_is_told_to_start_again(plain, monkeypatch):
    """Seen in a round: Linux by itself stands still after a panic, so nothing came back that could be looked at."""
    ordered = []
    monkeypatch.setattr(elsewhere.subprocess, "run", lambda words, **_: ordered.append(words) or subprocess.CompletedProcess(words, 0, "asked_ns=1\n"))
    one = elsewhere.Round.__new__(elsewhere.Round)
    one.target, one.plain = "62", plain
    assert one.crash() == {"asked_ns": "1"}
    assert ordered[0][2:] == ["crash", "62", *(["--restart", "10"] if plain else [])]


ALIVE, RUNS_THERE = '{"failure": "conflict", "reason": "... or add --now if ..."}', '{"failure": "conflict", "reason": "... runs it"}'


@pytest.mark.parametrize("knows_now, says, asked, word", [
    (False, [(0, "{}")], [()], (0, "{}", None)),
    (True, [(4, ALIVE), (0, "{}")], [(), ("--now",)], (0, "{}", dict(code=4, answer=ALIVE))),
    (True, [(4, RUNS_THERE)], [()], (4, RUNS_THERE, dict(code=4, answer=RUNS_THERE))),
    (True, [(0, "{}")], [()], (0, "{}", dict(code=0, answer="{}"))),
])
def test_the_operator_says_now_only_after_a_refusal_that_asks_for_it(knows_now, says, asked, word):
    one, heard, says = elsewhere.Round.__new__(elsewhere.Round), [], list(says)
    one.machine, one.vx = M, lambda *words, fails: heard.append(words) or says.pop(0)
    assert one.word(knows_now) == word
    assert heard == [("machine", "back", M, "--silent", *more) for more in asked]


def test_a_vx_that_knows_now_has_to_refuse_without_it():
    files = good()
    files["back"]["without_now"] = dict(code=4, answer=ALIVE)
    assert names(files) == set()
    files["back"]["without_now"] = dict(code=0, answer="{}")
    assert names(files) == {"not_refused"}


def test_a_vx_that_knows_now_does_not_want_it_for_a_server_that_the_cluster_calls_dead():
    files = cut()
    files["meta"]["late"] = True
    files["back"]["without_now"] = dict(code=0, answer="{}")
    assert names(files) == set()
    files["back"]["without_now"] = dict(code=4, answer=ALIVE)
    assert names(files) == {"refused"}


def test_a_monitor_that_closes_a_file_meanwhile_is_still_seen(tmp_path):
    """Seen in a round: one look of 101 did not have the machine, and the looks before and after it had the same program."""
    one = tmp_path / "97"
    for name in ("fd", "fdinfo"):
        (one / name).mkdir(parents=True)
        (one / name / "3").symlink_to(tmp_path / "closed")
    (one / "cmdline").write_bytes(b"/usr/lib/virtax/virtax-vmm\0--socket\0/run/virtax/vmm/raised-mch_1.sock\0")
    (one / "maps").write_text("")
    (one / "stat").write_text("97 (virtax-vmm) S " + " ".join(["0"] * 10 + ["50", "40"] + ["0"] * 6 + ["64"] + ["0"] * 31))
    assert [(m["pid"], m["used"]) for m in elsewhere.monitors("mch_1", tmp_path)] == [(97, 0.9)]
    assert elsewhere.monitors("mch_2", tmp_path) == []


def kvm(sys, name, exits, *threads):
    """A machine as KVM shows it below /sys: its folder has the number of the thread that made it and of the open file."""
    folder = sys / "kernel/debug/kvm" / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "exits").write_text(exits)
    for n, thread in enumerate(threads):
        (folder / f"vcpu{n}").mkdir(exist_ok=True)
        (folder / f"vcpu{n}/pid").write_text(f"{thread}\n")


def monitor(tmp_path, made=True):
    """A monitor with the number 97 that has the machine mch_1. Its thread 99 runs the processor. The one that made the machine has ended."""
    one = tmp_path / "proc/97"
    for name in ("fd", "fdinfo", "task/97", "task/99"):
        (one / name).mkdir(parents=True)
    if made:
        (one / "fd/8").symlink_to("anon_inode:kvm-vm")
    (one / "fdinfo/9").write_text("pos:\t0\niff:\ttap7\n")
    (one / "cmdline").write_bytes(b"/usr/lib/virtax/virtax-vmm\0--socket\0/run/virtax/vmm/raised-mch_1.sock\0")
    (one / "maps").write_text("")
    (one / "stat").write_text("97 (virtax-vmm) S " + " ".join(["0"] * 10 + ["50", "40"] + ["0"] * 6 + ["64"] + ["0"] * 20 + ["30"] + ["0"] * 9))
    sent = tmp_path / "sys/class/net/tap7/statistics"
    sent.mkdir(parents=True)
    (sent / "rx_packets").write_text("5\n")
    kvm(tmp_path / "sys", "55-8", "7\n", 60)  # Another monitor has this one.
    return tmp_path / "proc", tmp_path / "sys"


@pytest.mark.parametrize("made, folder, exits", [
    (False, None, 0), (True, ("103-8", "1200\n", 99), 1200), (True, ("99-4", "1200\n", 99), 1200), (True, ("103-8", "0\n", 0), 0),
    (True, None, None), (True, ("103-8", "", 99), None), (True, ("103-8", "1200\n", 98), None)])
def test_what_the_machine_itself_ran_is_told_from_what_its_monitor_did(tmp_path, made, folder, exits):
    """A monitor that has not made its machine yet ran nothing. One that has, on a Linux that does not tell KVM's counts, is not known."""
    proc, sys = monitor(tmp_path, made)
    if folder:
        kvm(sys, *folder)
    [has] = elsewhere.monitors("mch_1", proc, sys)
    assert (has["guest"], has["exits"], has["sent"]) == (0.3, exits, 5)


def test_a_monitor_of_which_nothing_says_whose_it_is_is_told_and_not_left_out(tmp_path, monkeypatch):
    proc, sys = monitor(tmp_path)
    (proc / "97/cmdline").write_bytes(b"/usr/lib/virtax/virtax-vmm\0--socket\0/run/virtax/vmm/7.sock\0")
    held = tmp_path / "held.json"
    # A worker that has held nothing yet has no such file, and the monitor is not this machine's.
    for said, has, unsure in ((None, 0, []), ('{"mch_1": {"taps": ["tap7"]}}', 1, []), ('{"mch_2": {"taps": ["tap7"]}}', 0, []), ('{"mch_1', 0, [97]), ("", 0, [97])):
        if said is not None:
            held.write_text(said)
        counts = elsewhere.Counts("mch_1", proc, sys, held)
        assert (len(counts.look()[0]), counts.unsure) == (has, unsure), said
        monkeypatch.setattr(elsewhere.monitors, "__defaults__", (proc, sys, held, None))
        if unsure:
            with pytest.raises(SystemExit, match="is not known"):
                elsewhere.all_monitors("mch_1")
        else:
            assert len(elsewhere.all_monitors("mch_1")) == has
    # One that names the machine is its, whatever the record says.
    (proc / "97/cmdline").write_bytes(b"/usr/lib/virtax/virtax-vmm\0--socket\0/run/virtax/vmm/raised-mch_1.sock\0")
    counts = elsewhere.Counts("mch_1", proc, sys, held)
    assert (len(counts.look()[0]), counts.unsure) == (1, [])


def test_the_highest_count_of_a_machine_stays_when_its_monitor_ends(tmp_path):
    proc, sys = monitor(tmp_path)
    kvm(sys, "103-8", "0\n", 0)
    counts = elsewhere.Counts("mch_1", proc, sys)
    [has], gone, strays = counts.look()
    assert (has["exits"], has["ran"], gone) == (0, None, []) and has["still"]
    kvm(sys, "103-8", "3\n", 99)
    counts.read()
    for left in ("", "1\n"):  # What is read of it while it is taken away.
        kvm(sys, "103-8", left, 99)
        counts.read()
    shutil.rmtree(sys / "kernel/debug/kvm/103-8")
    shutil.rmtree(proc / "97")
    counts.read()
    here, [last], strays = counts.look()
    assert here == [] and (last["pid"], last["exits"], last["guest"], strays) == (97, 3, 0.3, [])
    assert has["still"] <= last["still"] <= last["ran"] <= time.clock_gettime(time.CLOCK_BOOTTIME)
    assert counts.look() == ([], [], [])


def test_a_machine_that_came_and_went_between_two_looks_is_told_if_it_ran(tmp_path):
    proc, sys = monitor(tmp_path)
    counts = elsewhere.Counts("mch_1", proc, sys)
    counts.look()
    for name, exits in (("200-8", "0\n"), ("201-8", "4\n")):
        kvm(sys, name, exits, 0)
        counts.read()
        shutil.rmtree(sys / "kernel/debug/kvm" / name)
        counts.read()
    _, _, strays = counts.look()
    assert [one["exits"] for one in strays] == [4] and counts.look()[2] == []
    kvm(sys, "202-9", "0\n", 0)  # It is there at a look and has not run yet, so nothing is known of it.
    counts.look()
    kvm(sys, "202-9", "5\n", 0)
    counts.read()
    shutil.rmtree(sys / "kernel/debug/kvm/202-9")
    assert [one["exits"] for one in counts.look()[2]] == [5]


def unseen(files, **more):
    for one in files["to"]:
        one.update(monitors=[], **more)
    return files


@pytest.mark.parametrize("round_", [good, cut, lambda: alive(1030)])
def test_that_no_look_has_the_machine_does_not_say_that_it_had_ended(round_):
    with pytest.raises(elsewhere.Incomplete, match="shows a monitor of the machine, and by its journal it had one until [0-9.]+ s after the first look"):
        elsewhere.judge(unseen(round_()))
    files = unseen(round_())
    files["said"]["journal"] = []
    with pytest.raises(elsewhere.Incomplete, match="its worker does not write that it ended it"):
        elsewhere.judge(files)
    # With another fault it is one of the notes.
    files["end"]["machine"].update(phase="stopped")
    faults, notes = elsewhere.judge(files)
    assert [name for name, _ in faults] == ["wrong_owner"] and any("no look at the target shows" in note for note in notes)
    assert not any("had ended on the target" in note for note in notes)


def test_a_machine_that_ended_before_the_first_look_did_so_by_the_journal():
    files = unseen(good())  # Its Linux began at 1005 s, and the first look came at 1020 s.
    files["said"]["journal"] = [one.replace("[  40.2]", "[  14.2]") for one in files["said"]["journal"]]
    faults, notes = elsewhere.judge(files)
    assert faults == [] and "the machine had ended on the target before it could be looked at" in notes


def test_a_look_that_could_not_tell_whose_a_monitor_is_did_not_see_the_target():
    files = good()
    for one in files["to"][100:120]:
        one["unsure"] = [70]
    with pytest.raises(elsewhere.Incomplete, match="not watched long enough, or the target not all the time"):
        elsewhere.judge(files)


def test_for_how_long_there_were_two_is_said_also_when_the_machine_never_ended():
    files = good()
    files["to"] = [dict(one, monitors=[dict(pid=70, began=12.0, used=one["up"])]) for one in files["to"]]
    files["said"]["journal"] = [one for one in files["said"]["journal"]
                                if not any(sentence in one for sentence in (*elsewhere.ENDED, elsewhere.MONITOR_ENDED))]
    faults, notes = elsewhere.judge(files)
    assert {name for name, _ in faults} == {"two_run", "no_reason_told"}
    seconds = (files["to"][-1]["ns"] - files["back"]["answered"]) / S
    assert any(f"there were two for at least {seconds:.1f} s" in note for note in notes)


def test_the_calls_are_dropped_before_the_move_is_asked_for(tmp_path):
    rules = tmp_path / "rules"
    said = mutes(tmp_path, f'case $1 in -f) cat > {rules};; list) echo "  counter packets 7 bytes 900 drop";; esac')
    assert said == [dict(listens=True, dropped=True), dict(runs=True, packets=7)]
    # A bare receipt must get through: without those the control nodes soon tell this server nothing more, not of the move either.
    assert f"tcp dport {elsewhere.NODES} ip length > {elsewhere.RECEIPT} counter drop" in rules.read_text()


def test_calls_that_were_not_dropped_are_said(tmp_path):
    assert mutes(tmp_path, "cat > /dev/null; exit 1")[0] == dict(listens=True, dropped=False)


def asked_for(folder, monkeypatch, *words, rig=None):
    """What `elsewhere.py run` would begin a round with."""
    begun = []
    monkeypatch.setattr(elsewhere, "run", lambda folder, args: begun.append(args) or 0)
    monkeypatch.setattr(sys, "argv", ["elsewhere.py", "run", str(folder), *words])
    if rig:
        monkeypatch.setenv("AYW_RIG", rig)
    else:
        monkeypatch.delenv("AYW_RIG", raising=False)
    elsewhere.main()
    return begun.pop()


@pytest.mark.parametrize("rig, words", [
    (None, ["--from", "one.example", "--to", "62"]),
    (None, ["--from", "61", "--to", "192.0.2.3"]),
    (None, ["--from", "61", "--to", "62", "--desk", "192.0.2.4"]),
    ("metal", ["--from", "61", "--to", "62"]),
    ("metal", ["--from", "61", "--to", "62", "--caller", "0.0.0.0"]),
    ("metal", ["--from", "61", "--to", "62", "--caller", "192.0.2.0/24"]),
    ("metal", ["--from", "61", "--to", "62", "--caller", "all"]),
])
def test_no_round_on_a_real_server_without_the_callers_address(rig, words, monkeypatch, tmp_path):
    with pytest.raises(SystemExit) as refused:
        asked_for(tmp_path, monkeypatch, *words, rig=rig)
    assert refused.value.code == 2


@pytest.mark.parametrize("rig, words, stands, more", [
    (None, [], [], []),
    ("metal", ["--caller", "192.0.2.7"], ["192.0.2.7/32"], ["--from", "192.0.2.7/32"]),
])
def test_only_the_caller_reaches_the_port_of_a_real_server(rig, words, stands, more, monkeypatch, tmp_path):
    one, port = made_with(rig, words, stands, monkeypatch, tmp_path)
    one.make("worker-2")
    assert port[port.index("--to") + 2:] == more


def test_a_port_that_virtax_opened_to_all_is_not_used(monkeypatch, tmp_path):
    one, port = made_with("metal", ["--caller", "192.0.2.7"], [], monkeypatch, tmp_path)
    with pytest.raises(ValueError, match="open to others"):
        one.make("worker-2")
    assert port[-3:] == ["port", "release", "port-1"] and one.caller is None


def made_with(rig, words, stands, monkeypatch, tmp_path):
    """A round whose vx answers at once. Its second part is what was said to `vx port`."""
    one, port = elsewhere.Round(tmp_path, asked_for(tmp_path, monkeypatch, "--from", "61", "--to", "62", *words, rig=rig)), []

    def vx(*said, **_):
        if said[0] == "port":
            port.extend(said)
        return dict(id=f"{said[0]}-1", ready=True, address="192.0.2.1", port=10000, **{"from": stands})

    monkeypatch.setattr(elsewhere, "on", lambda *_: "dsk_1")
    monkeypatch.setattr(elsewhere, "Caller", lambda *_: SimpleNamespace(start=lambda: None, last=dict(line=10)))
    one.vx, one.on_worker = vx, lambda _: True
    return one, port
