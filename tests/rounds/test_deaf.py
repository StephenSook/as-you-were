"""A machine of which one processor or one queue of its card stands still after a crash, while the rest answers as before."""
import copy
import hashlib
import itertools
import json
import os
from pathlib import Path
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import arms  # noqa: E402
import deaf  # noqa: E402
import plain  # noqa: E402

RESULTS = HERE.parent.parent / "results"
OURS, ALONE = HERE / "recorded/ours-365fe78ab", RESULTS / "plain-0.1.19-1"


def free_port():
    with socket.create_server(("127.0.0.1", 0)) as door:
        return door.getsockname()[1]


@pytest.fixture
def guest():
    """The program of the machine on this computer. Here others could reach it if it listened on every address."""
    port = free_port()
    program = (HERE / "deaf_guest.py").read_text().replace('"0.0.0.0"', '"127.0.0.1"') + f"beside({port})\ntime.sleep(600)\n"
    child = subprocess.Popen(["python3", "-I", "-c", program])
    yield child.pid, port
    child.kill()
    child.wait()


def children(process):
    return [int(x) for x in subprocess.run(["pgrep", "-P", str(process)], capture_output=True, text=True).stdout.split()]


@pytest.mark.parametrize("stopped", [True, False])
def test_a_processor_whose_program_stands_still_is_found(tmp_path, monkeypatch, guest, stopped):
    monkeypatch.setattr(deaf, "STILL", 1)
    process, port = guest
    assert deaf.ask("127.0.0.1", port, tmp_path / "looks", ["0", "1"])
    crash = deaf.now()
    processor = max(os.sched_getaffinity(0))
    if stopped:
        [door] = children(process)
        [one] = [x for x in children(door) if os.sched_getaffinity(x) == {processor}]
        os.kill(one, signal.SIGSTOP)
    assert deaf.ask("127.0.0.1", port, tmp_path / "looks", ["0", "1"])
    word, said = deaf.judge(deaf.read(tmp_path / "looks"), crash, calm=True)
    if stopped:
        assert (word, said.split(" timer any more")[0]) == ("HALF DEAF", f"processor {processor} of the machine gets no"), said
    else:
        assert (word, said.split(" was still counting when we last looked, and ")[0]) == ("WHOLE", f"each of the machine's {len(os.sched_getaffinity(0))} processors"), said


@pytest.mark.skipif(len(os.sched_getaffinity(0)) < 2, reason="this computer has one processor only")
def test_a_processor_that_the_machine_no_longer_has_is_found(tmp_path, monkeypatch, guest):
    """Linux moves its process to another processor, where it counts on. The program has to find by itself which ones are left."""
    monkeypatch.setattr(deaf, "STILL", 1)
    process, port = guest
    assert deaf.ask("127.0.0.1", port, tmp_path / "looks", ["0", "1"])
    crash = deaf.now()
    [door] = children(process)
    left = os.sched_getaffinity(0) - {gone := max(os.sched_getaffinity(0))}
    os.sched_setaffinity(door, left)
    assert deaf.ask("127.0.0.1", port, tmp_path / "looks", ["0", "1"])
    word, said = deaf.judge(deaf.read(tmp_path / "looks"), crash, calm=True)
    assert word == "HALF DEAF" and said.startswith(f"processor {gone} of the machine is gone: it had {len(left) + 1} before the crash and {len(left)} "), said


def test_the_programs_go_when_the_one_beside_them_goes(guest):
    process, port = guest
    assert deaf.look("127.0.0.1", port)["said"]
    [door] = children(process)
    all_of_them = [door, *children(door)]
    assert len(all_of_them) == 1 + len(os.sched_getaffinity(0))
    os.kill(process, signal.SIGKILL)
    end = time.monotonic() + 10
    while any(Path(f"/proc/{x}").exists() for x in all_of_them) and time.monotonic() < end:
        time.sleep(0.1)
    assert not [x for x in all_of_them if Path(f"/proc/{x}").exists()]


def test_a_caller_who_gets_no_answer_says_so(tmp_path, monkeypatch):
    monkeypatch.setattr(deaf, "PATIENCE", 0.2)
    monkeypatch.setattr(deaf, "LONG", 1)
    with socket.create_server(("127.0.0.1", 0), backlog=1024) as door:
        assert not deaf.ask("127.0.0.1", door.getsockname()[1], tmp_path / "looks", ["0"])
    [row] = deaf.read(tmp_path / "looks")
    assert row["said"] is None and row["tries"] == 2 and len(row["new"]) == deaf.MANY and not any(took for _, took, _ in row["new"])


@pytest.mark.parametrize("silent,word,when", [((False, True, True), "HALF DEAF", "gets no interrupt any more"), ((True, False, True), "WHOLE", None),
                                              ((True, True, False), "HALF DEAF", "got no interrupt for a while")])
def test_a_queue_that_stands_still_is_found_by_the_connections_that_come_in_there(tmp_path, monkeypatch, silent, word, when):
    """Half of them get no answer. At one look alone that can be a moment in which something else was slow."""
    monkeypatch.setattr(deaf, "PATIENCE", 1)
    monkeypatch.setattr(deaf, "STILL", 0)
    counts, number, now_silent, kept = itertools.count(), itertools.count(), [], []
    with socket.create_server(("127.0.0.1", 0), backlog=1024) as door:

        def talk():
            while True:
                try:
                    other = door.accept()[0]
                except OSError:
                    return
                if next(number) % 2 and now_silent:
                    kept.append(other)
                    continue
                with other:
                    count = next(counts)
                    other.sendall(json.dumps({"boot": "b", "processors": [0, 1], "counts": [count, count], "came_in": 0, "interrupts": {}}).encode() + b"\n")

        threading.Thread(target=talk, daemon=True).start()
        port = door.getsockname()[1]
        assert deaf.ask("127.0.0.1", port, tmp_path / "looks", ["0", "0"])
        crash = deaf.now()
        for one in silent:
            now_silent[:] = [True] * one
            assert deaf.ask("127.0.0.1", port, tmp_path / "looks", ["0"])
    found, said = deaf.judge(deaf.read(tmp_path / "looks"), crash, calm=True)
    assert found == word, said
    assert (f"a queue of the machine's card {when}: 16 of 32 and 16 of 32 new connections got no answer" if when
            else f"{96 - 16 * sum(silent)} of 96 new connections were answered") in said


BOOT, OTHER = "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222"


def looks(crash, boot=BOOT):
    """Two before the crash and three after it, of a machine with two processors in which all is well."""
    made = []
    for place, at in enumerate((-9, -3, 8, 63, 69)):
        when, went_on = crash + at * 10**9, 50 * place + 50
        queues = {"timer": {"counts": [went_on, went_on]}, "virtio1-input.1": {"counts": [0, went_on], "to": "1"}}
        made.append({"asked_ns": when, "ns": when + 10**7, "new": [[40000 + i, 3.1, i % 2] for i in range(32)],
                     "said": {"boot": boot if at > 0 else BOOT, "processors": [0, 1], "counts": [went_on, went_on], "came_in": 0, "interrupts": queues}})
    return made


def stands_still(made):
    for look in made[2:]:
        look["said"]["counts"][1] = 127


def queue_stands_still(made):
    for look in made[2:]:
        look["new"] = [[port, None, "TimeoutError: timed out"] if to else [port, took, to] for port, took, to in look["new"]]


def is_gone(made):
    made[-1].update(ns=made[-1]["ns"] + 30 * 10**9, said=None, tries=3, new=[[40000, None, "TimeoutError: timed out"]] * 16)


def before_already(made):
    made[1]["said"]["counts"][0] = made[0]["said"]["counts"][0]


def never_came_back(made):
    """Not one answer after the crash, at none of the looks."""
    for look in made[2:]:
        look.update(ns=look["asked_ns"] + 30 * 10**9, said=None, tries=3, new=[[40000, None, "TimeoutError: timed out"]] * 16)


def started_anew(made):
    for look in made[2:]:
        look["said"]["boot"] = OTHER


def deaf_before_and_started_anew(made):
    before_already(made)
    started_anew(made)


def nothing_asked(made):
    del made[2:]


def no_answer_before(made):
    for look in made[:2]:
        look["said"] = None


def silent_for_a_while(made, at, seconds):
    """The machine answered, and then there were looks without an answer until it answered again."""
    crash, one = made[1]["ns"] + 3 * 10**9 - 10**7, copy.deepcopy(made[-1])
    for place in range(seconds // 30):
        when = crash + (at + 30 * place) * 10**9
        made.append(copy.deepcopy(one) | {"asked_ns": when, "ns": when + 30 * 10**9, "said": None, "tries": 3, "new": [[40000, None, "TimeoutError: timed out"]] * 16})
    for later in (6, 12):
        look = copy.deepcopy(one)
        look.update(asked_ns=crash + (at + seconds + later) * 10**9, ns=crash + (at + seconds + later) * 10**9 + 10**7)
        look["said"]["counts"] = [9000 + 50 * later] * 2
        made.append(look)


def minutes_in_the_middle(made):
    silent_for_a_while(made, 75, 540)


def twice_and_the_second_was_longer(made):
    silent_for_a_while(made, 75, 30)
    silent_for_a_while(made, 125, 60)


def late_answer_in_the_middle(made):
    """All 16 connections of the look's first try were without an answer for 10 s, and then one of its second try got one."""
    made[3].update(asked_ns=made[3]["asked_ns"] - 11 * 10**9, tries=2)


def came_back_late(made):
    made[2]["said"] = None
    made[2].update(asked_ns=made[2]["asked_ns"] - 6 * 10**9, ns=made[2]["ns"] + 24 * 10**9, tries=3, new=[[40000, None, "TimeoutError: timed out"]] * 16)


def came_back_while_it_was_asked(made):
    """The usual comeback of a real server: the look began before it, and its third try got an answer."""
    made[2].update(asked_ns=made[2]["asked_ns"] - 6 * 10**9, ns=made[2]["ns"] + 22 * 10**9, tries=3)


def dying_linux_answered(made):
    came_back_late(made)
    crash, one = made[1]["ns"] + 3 * 10**9 - 10**7, copy.deepcopy(made[1])
    one.update(asked_ns=crash + 3 * 10**8, ns=crash + 4 * 10**8)
    one["said"]["counts"] = [133, 133]
    made.insert(2, one)


def slow_to_start(made):
    """The program in the machine was about to start when the first look began, long before the crash."""
    made[0]["asked_ns"] -= 15 * 10**9


def processor_is_gone(made):
    for look in made[2:]:
        for key in ("processors", "counts"):
            del look["said"][key][1]


def processor_was_gone_for_one_look(made):
    for key in ("processors", "counts"):
        del made[3]["said"][key][0]


def processor_was_gone_before(made):
    made[1]["said"]["processors"], made[1]["said"]["counts"] = [0], [100]


def counts_anew(made):
    for place, look in enumerate(made[3:]):
        look["said"]["counts"] = [10 + 60 * place] * 2


def silent_before(made):
    look = copy.deepcopy(made[0])
    look.update(asked_ns=look["asked_ns"] + 10**9, ns=look["ns"] + 2 * 10**9, said=None)
    made.insert(1, look)


def queue_stood_still_for_a_while(made):
    for look in made[2:4]:
        look["new"] = [[port, None, "TimeoutError: timed out"] if to else [port, took, to] for port, took, to in look["new"]]


def one_slow_look(made):
    made[3]["new"][0] = [40000, None, "TimeoutError: timed out"]


def one_before(made):
    del made[0]


def none_counted_before(made):
    del made[0]
    made[0]["said"]["counts"][1] = 0


def too_few(made):
    del made[3:]


def starts_again_and_again(made):
    for place, look in enumerate(made[2:]):
        look["said"]["boot"] = BOOT.replace("1", str(place + 3))


def moved(made):
    for look in made[2:]:
        look["said"]["interrupts"]["virtio1-input.1"]["to"] = "0"


@pytest.mark.parametrize("change,word,words", [
    (lambda made: None, "WHOLE", "each of the machine's 2 processors was still counting when we last looked, 69 s after the crash, and 96 of 96 new connections were answered, "
                           "which came in on processors 0, 1"),
    (stands_still, "HALF DEAF", "processor 1 of the machine gets no timer any more: its count stood still from 8 s to 69 s after the crash, while the machine answered"),
    (queue_stands_still, "HALF DEAF", "a queue of the machine's card gets no interrupt any more: 16 of 32 and 16 of 32 new connections got no answer 63 s and 69 s "
                            "after the crash, and the others came in on processor 0"),
    (is_gone, "SILENT", "none of 48 new connections to the machine was answered any more from 69 s to 99 s after the crash"),
    (before_already, "INCOMPLETE", "processor 0 of the machine did not count before the crash already"),
    (one_before, "WHOLE", "each of the machine's 2 processors was still counting"),
    (none_counted_before, "INCOMPLETE", "1 looks before the crash, and none of them says that each processor counted"),
    (never_came_back, "SILENT", "none of 144 new connections to the machine was answered from 8 s to 99 s after the crash"),
    (started_anew, "STARTED ANEW", "the machine that answered 8 s after the crash has another boot id than the one before it"),
    (deaf_before_and_started_anew, "STARTED ANEW", "the machine that answered 8 s after the crash has another boot id"),
    (minutes_in_the_middle, "WAS SILENT", "the machine was back 8 s after the crash, and then answered nothing from 75 s to 621 s after it"),
    (twice_and_the_second_was_longer, "WAS SILENT", "and then answered nothing from 125 s to 191 s after it, the longest of 2 such times"),
    (late_answer_in_the_middle, "WAS SILENT", "and then answered nothing from 52 s to 63 s after it"),
    (came_back_late, "WHOLE", "64 of 64 new connections were answered, which came in on processors 0, 1; it was back "
                              "63 s after the crash at the latest, and 1 looks before that got no answer"),
    (came_back_while_it_was_asked, "WHOLE", "96 of 96 new connections were answered, which came in on processors 0, 1; it was back 30 s after the crash at the latest"),
    (slow_to_start, "WHOLE", "96 of 96 new connections were answered"),
    (dying_linux_answered, "WHOLE", "it was back 63 s after the crash at the latest, and 1 looks before that got no answer"),
    (processor_is_gone, "HALF DEAF", "processor 1 of the machine is gone: it had 2 before the crash and 1 8 s after it"),
    (processor_was_gone_for_one_look, "HALF DEAF", "processor 0 of the machine is gone: it had 2 before the crash and 1 63 s after it"),
    (processor_was_gone_before, "INCOMPLETE", "processor 1 of the machine was gone before the crash already"),
    (counts_anew, "STARTED ANEW", "the program in the machine had counted further before than 63 s after the crash, so it is another one now"),
    (silent_before, "INCOMPLETE", "the machine was silent before the crash already"),
    (queue_stood_still_for_a_while, "HALF DEAF", "a queue of the machine's card got no interrupt for a while: 16 of 32 and 16 of 32 new connections "
                                                 "got no answer 8 s and 63 s after the crash"),
    (one_slow_look, "WHOLE", "95 of 96 new connections were answered"),
    (nothing_asked, "INCOMPLETE", "there was no look after the crash"),
    (no_answer_before, "INCOMPLETE", "no look before the crash had an answer"),
    (too_few, "INCOMPLETE", "1 looks after the crash, and no two of them 5 s apart at one machine"),
    (starts_again_and_again, "STARTED ANEW", "the machine that answered 8 s after the crash has another boot id"),
    (moved, "WHOLE", "virtio1-input.1 comes at processor 0 now and came at 1 before")])
def test_what_the_looks_say(change, word, words):
    made = looks(10**12)
    change(made)
    found, said = deaf.judge(made, 10**12)
    assert found == word and words in said, said


def test_a_machine_that_has_to_start_anew_has_to_be_whole_afterwards():
    """That of a server with virtax alone. One that then starts again and again is not."""
    for change, word, words in ((started_anew, "WHOLE", "each of the machine's 2 processors was still counting"),
                                (starts_again_and_again, "INCOMPLETE", "3 looks after the crash, and no two of them 5 s apart at one machine"),
                                (never_came_back, "SILENT", "none of 144 new connections")):
        made = looks(10**12)
        change(made)
        found, said = deaf.judge(made, 10**12, anew=True)
        assert found == word and words in said, said


def test_the_program_says_it_with_its_exit_code(tmp_path):
    for change, code, word in ((lambda made: None, 0, "WHOLE"), (started_anew, 1, "STARTED ANEW"), (never_came_back, 1, "SILENT"),
                               (minutes_in_the_middle, 1, "WAS SILENT"), (stands_still, 1, "HALF DEAF"), (nothing_asked, 2, "INCOMPLETE")):
        made, file = looks(10**12), tmp_path / "looks"
        change(made)
        file.write_text("".join(json.dumps(x) + "\n" for x in made))
        run = subprocess.run(["python3", "-I", HERE / "deaf.py", "check", file, str(10**12)], capture_output=True, text=True)
        assert (run.returncode, run.stdout.split(":")[0]) == (code, word), run.stdout + run.stderr


def test_what_cannot_be_read_says_nothing_of_the_machine(tmp_path):
    """Whoever asked can have been killed in the middle of a line. An error of Python's own would end with 1, as a bad machine does."""
    whole = "".join(json.dumps(x) + "\n" for x in looks(10**12))
    for text, crash, why in ((whole[:-200], 10**12, "line 5 of looks is broken off"), (whole + "\n", 10**12, "line 6 of looks is broken off"),
                             ("", 10**12, "no look before the crash"), ("{}\n", 10**12, "KeyError"), (whole, "soon", "invalid literal"), (None, 10**12, "No such file")):
        if text is None:
            (tmp_path / "looks").unlink()
        else:
            (tmp_path / "looks").write_text(text)
        run = subprocess.run(["python3", "-I", HERE / "deaf.py", "check", tmp_path / "looks", str(crash)], capture_output=True, text=True)
        assert run.returncode == 2 and run.stdout.startswith("INCOMPLETE: ") and why in run.stdout, (why, run.stdout, run.stderr)
    assert subprocess.run(["python3", "-I", HERE / "deaf.py", "chekc"], capture_output=True).returncode == 2


def round_with(folder, recorded, change, there=True):
    """A copy of a recorded round in which these looks were made too."""
    into = folder / recorded.name
    shutil.copytree(recorded, into)
    meta = json.loads((into / "meta.json").read_text())
    made = looks(meta["crash_ns"], BOOT if recorded == OURS else OTHER)
    change(made)
    (into / "meta.json").write_text(json.dumps(meta | {"looks": "deaf.jsonl"}))
    if there:
        (into / "deaf.jsonl").write_text("".join(json.dumps(x) + "\n" for x in made))
    names = sorted(x.name for x in into.iterdir() if x.name != "SHA256SUMS")
    (into / "SHA256SUMS").write_text("".join(f"{hashlib.sha256((into / x).read_bytes()).hexdigest()}  {x}\n" for x in names))
    return into


@pytest.mark.parametrize("recorded", [OURS, ALONE], ids=["ours", "alone"])
@pytest.mark.parametrize("change,word,words", [(stands_still, "HALF DEAF", "processor 1 of the machine gets no timer any more: "),
                                               (queue_stands_still, "HALF DEAF", "a queue of the machine's card gets no interrupt any more: "),
                                               (is_gone, "SILENT", "none of 48 new connections to the machine was answered any more")])
def test_half_a_machine_is_a_verdict_of_its_own_with_our_build_and_without_it(tmp_path, capsys, recorded, change, word, words):
    folder = round_with(tmp_path, recorded, change)
    assert plain.check([folder]) == 1
    first, *_, counted, _ = capsys.readouterr().out.splitlines()
    assert first.startswith(f"{word}: {words}") and counted.endswith(f"1 {plain.HALVES[word]}") and "1 rounds" in counted, counted


def test_a_machine_that_was_silent_for_a_while_has_not_carried_on(tmp_path, capsys):
    assert plain.check([round_with(tmp_path, OURS, minutes_in_the_middle)]) == 1
    first, *_, counted, _ = capsys.readouterr().out.splitlines()
    assert first.startswith("WAS SILENT: ") and counted.endswith("0 carried on, 0 did not carry on, 1 silent for a while later"), counted


def test_a_round_whose_looks_were_broken_off_is_incomplete(tmp_path):
    folder = round_with(tmp_path, OURS, lambda made: None)
    broken = (folder / "deaf.jsonl").read_bytes()[:-100]
    sums = (folder / "SHA256SUMS").read_text().replace(hashlib.sha256((folder / "deaf.jsonl").read_bytes()).hexdigest(), hashlib.sha256(broken).hexdigest())
    (folder / "deaf.jsonl").write_bytes(broken)
    (folder / "SHA256SUMS").write_text(sums)
    code, _, said, _ = plain.judge(folder, {})
    assert code == 2 and "line 5 of deaf.jsonl is broken off" in said, said


def test_a_machine_of_ours_that_starts_anew_after_it_carried_on_has_not_carried_on(tmp_path, capsys):
    assert plain.check([round_with(tmp_path, OURS, started_anew)]) == 1
    first, *_, counted, _ = capsys.readouterr().out.splitlines()
    assert first.startswith("STARTED ANEW: ") and counted.endswith("0 carried on, 0 did not carry on, 1 started anew later"), counted


@pytest.mark.parametrize("recorded,word", [(OURS, "CARRIED ON As You Were"), (ALONE, "CONTROL plain virtax")], ids=["ours", "alone"])
def test_a_whole_machine_changes_nothing_but_a_line(tmp_path, recorded, word):
    code, _, said, shown = plain.judge(round_with(tmp_path, recorded, lambda made: None), {})
    before = plain.judge(recorded, {})
    assert (code, before[0], shown.pop("whole")) == (0, 0, "WHOLE") and shown == before[3]
    assert said.startswith(word) and said.splitlines()[:-1] == before[2].splitlines(), said
    assert "each of the machine's 2 processors was still counting" in said.splitlines()[-1]
    # When the machine was back is said once, by the caller who tried again and again: a look is made only every now and then.
    assert said.count("a new connection") == 1 and "at the latest" not in said, said


def test_looks_that_say_nothing_or_are_not_there_make_no_whole_round(tmp_path):
    for name, change, there, why in (("a", too_few, True, "no two of them 5 s apart"), ("b", lambda made: None, False, "does not have deaf.jsonl")):
        code, _, said, _ = plain.judge(round_with(tmp_path / name, OURS, change, there), {})
        assert code == 2 and why in said, said


def test_a_machine_that_is_lost_stays_lost_whatever_the_looks_say(tmp_path):
    folder = round_with(tmp_path, OURS, too_few)
    meta = json.loads((folder / "meta.json").read_text())
    (folder / "meta.json").write_text(json.dumps(meta | {"server_boot_after": "00000000-0000-4000-8000-000000000000"}))
    sums = [line.split("  ")[1] for line in (folder / "SHA256SUMS").read_text().splitlines()]
    (folder / "SHA256SUMS").write_text("".join(f"{hashlib.sha256((folder / x).read_bytes()).hexdigest()}  {x}\n" for x in sums))
    code, word, said, _ = plain.judge(folder, {})
    assert (code, word) == (1, "did not carry on") and said.startswith("LOST As You Were") and "no two of them 5 s apart" in said, said


def test_the_table_says_it():
    alone, ours = ({**plain.judge(x, {})[3]} for x in (ALONE, OURS))
    assert "card queue" not in arms.table([alone], [ours], "0.1.19"), "nobody asked these"
    whole, half = ({**copy.deepcopy(x), "whole": "HALF DEAF" if x is ours else "WHOLE"} for x in (alone, ours))
    [row] = [x for x in arms.table([whole], [half], "0.1.19").splitlines() if "card queue" in x]
    assert [x.strip() for x in row.split("|")[1:4]] == ["Each processor and card queue of the machine afterwards", "works", "HALF DEAF"], row
    [row] = [x for x in arms.table([alone], [ours, half], "0.1.19").splitlines() if "card queue" in x]
    assert [x.strip() for x in row.split("|")[2:4]] == ["not asked", "HALF DEAF, not asked in 1"], row
    assert arms.whole([whole, half, half, {"whole": "SILENT"}]) == "HALF DEAF in 2 of 4, SILENT in 1 of 4"
