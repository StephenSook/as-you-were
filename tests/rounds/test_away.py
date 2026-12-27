# SPDX-License-Identifier: Apache-2.0
"""The judge of away.py against output that is made up here: a good round, and the same with one thing wrong."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import zlib

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import away  # noqa: E402
import cluster_sum  # noqa: E402

M, S = "mch_0123abcd", 1_000_000_000
# In seconds: the crash (or, without one, the moment at which it would come), and the steps after it.
BEGUN, AWAY, RESTART, READY, HOME, END = 1000, 1040, 1060, 1072, 1090, 1100
STATUS = [away.YES, "protected against the loss of the whole server: no"]


def line(number, boot):
    text = f"{number} {boot} {1700000000 + number / 5:.3f}"
    return f"{text} {zlib.crc32(text.encode()):08x}"


def said(second, count, boot="guest-1", run="a", **more):
    number = int((second - 900) * 5)
    ended = "ConnectionResetError" if second > RESTART + 1 else None
    return dict(count=count, boot=boot, run=run, line=number, mark=line(number, boot)[-8:], up=float(second - 890), far_ended=ended, **more)


def seen(second, count):
    return said(second, count, look=dict(still_bad=0, still=away.STILL, busy_bad=0, busy=away.BUSY, turn=1))


def server(boot, monitors, second=0, kept="", ready=True):
    had = [dict(pid=900 + n, began=5.0, used=1.0) for n in range(monitors)]
    return dict(boot=boot, second=second, monitors=had, memory="", kept=kept, status=STATUS if ready else ["no"], code=int(not ready))


def good(plain=False):
    """Asked ten times a second. The server is last known to run at 1000 s, and still answers a question of that moment. The next
    one is answered at 1002 s, by the comeback, and the one of each move a third of a second late."""
    ticks, late = [900 + n / 10 for n in range(2000)], {} if plain else {1000.1: 1002.0}
    old, count = [dict(ns=900 * S, local=4000)], 0
    for tick in ticks:
        come = late.get(tick, tick + 0.05)
        if not plain and 1000.1 < tick < 1002 or AWAY + 3 < tick < AWAY + 3.3 or HOME + 3 < tick < HOME + 3.3:
            continue
        count += 1
        old.append(dict(ns=int(come * S), asked=int(tick * S), answer=dict(q=count, **said(come, count * 10))))
    new = [dict(ns=int((n + 0.31) * S), asked=int((n + 0.3) * S), answer=dict(q=1, **said(n + 0.31, int((n - 900) * 100) + 5)))
           for n in range(901, END)]
    first, crashed, again = "linux-1", "linux-1" if plain else "linux-2", "linux-3"
    behind = 0 if plain else 1

    def stage(name, at, number, a, b, on):
        return dict(ns=at * S, stage=name, look=seen(at, number), get=dict(on=on, phase="running"), text="", nodes={}, a=a, b=b)

    stages = [stage("before", 990, 3, server(first, 1, kept=M), server("other", 0), "worker-2")]
    if not plain:
        stages.append(stage("back", 1035, 13, server(crashed, 1, behind, M, False), server("other", 0), "worker-2"))
    stages += [stage("away", 1055, 23, server(crashed, 0, behind, "", plain), server("other", 1, kept=M), "worker-3"),
               stage("restarted", 1085, 33, server(again, 0), server("other", 1, kept=M), "worker-3"),
               stage("home", 1098, 43, server(again, 1, kept=M), server("other", 0), "worker-2")]
    confirmed = int((1099.95 - 900) * 5) + 5
    files = dict(
        meta=dict(plain=plain, machine=M, begun=BEGUN * S, settle=30, a=dict(worker="worker-2"), b=dict(worker="worker-3")),
        steps=[dict(ns=(AWAY + 4) * S, what="moved away", asked=AWAY * S, there=(AWAY + 4) * S), dict(ns=RESTART * S, what="restart", asked=RESTART * S),
               dict(ns=READY * S, what="ready"), dict(ns=(HOME + 4) * S, what="moved home", asked=HOME * S, there=(HOME + 4) * S)],
        old=old, new=new, far=[dict(ns=int((900 + n / 10) * S), of=50, line=[str(n), "guest-1"]) for n in range(1, 1610)],
        moves=[dict(name=name, code=0) for name in ("away", "home")], stages=stages,
        reads=dict(running=END * S, started=(END + 30) * S), started=dict(boot="guest-2"), blob=dict(has="ab", want="ab"))
    files["old"] = [row for row in old if row["ns"] < END * S]
    running = [line(n, "guest-1") for n in range(1, confirmed)]
    files["lines-running"] = "\n".join(running) + "\n"
    files["lines-started"] = "\n".join(running + [line(n, "guest-2") for n in range(confirmed, confirmed + 9)]) + "\n"
    if not plain:
        files["crash"] = dict(asked_ns=str(int(999.8 * S)), panic_after_ns=str(BEGUN * S), panic="sysrq triggered crash")
    return files


def names(files):
    return {name for name, _ in away.judge(files)[0]}


def at(files, name):
    return next(row for row in files["stages"] if row["stage"] == name)


def step(files, name):
    return next(row for row in files["steps"] if row["what"] == name)


@pytest.mark.parametrize("plain", [False, True])
def test_a_good_round_has_no_fault(plain):
    faults, notes, times = away.judge(good(plain))
    assert faults == []
    assert times["away_silent_ms"] == times["home_silent_ms"] == 300.0 and times["restart_silent_ms"] == 100.0
    assert times.get("crash_silent_ms") == (None if plain else 1950.0)
    assert (times["away_took_s"], times["ready_s"], times["away_orders"]) == (4.0, 12.0, 1)
    assert (times["new_failed"], times["new_tried"], times["own_went_on"]) == (0, 54, False)
    assert any("ended with the restart of the first server" in note for note in notes)


def broken(files):
    files["old"].append(dict(ns=END * S, error="ConnectionResetError: reset"))


def second_connection(files):
    files["old"].insert(50, dict(ns=950 * S, local=4001))


def anew(files):
    at(files, "home")["look"]["boot"] = "guest-9"


def another_run(files):
    files["new"][-1]["answer"]["run"] = "b"


def backwards(files):
    files["old"][-1]["answer"]["count"] = 1


def twice(files):
    files["new"][-1]["answer"]["count"] = files["new"][-2]["answer"]["count"]


def wrong_page(files):
    at(files, "away")["look"]["look"]["busy_bad"] = 1


def wrong_piece(files):
    at(files, "home")["look"]["look"]["still_bad"] = 1


def mute(files):
    at(files, "restarted")["look"] = dict(error="TimeoutError: timed out")


def elsewhere_by_word(files):
    at(files, "home")["get"]["on"] = "worker-3"


def two_of_it(files):
    at(files, "away")["a"]["monitors"] = at(files, "away")["b"]["monitors"]


def nowhere(files):
    at(files, "home")["a"]["monitors"] = []


def folder_left(files):
    at(files, "away")["a"]["kept"] = f"/keep/machines: {M}"


def usual_start(files):
    at(files, "away")["a"]["second"] = 0


def not_restarted(files):
    at(files, "restarted")["a"]["boot"] = at(files, "away")["a"]["boot"]


def unprotected(files):
    at(files, "home")["a"]["status"] = ["protected against a crash of this server's Linux: no"]


def code_of_status(files):
    at(files, "away")["b"]["code"] = 1


def says_too_much(files):
    at(files, "away")["a"]["status"] = STATUS


def own_ended_early(files):
    files["far"] = [row for row in files["far"] if row["ns"] < 1044 * S]


def own_twice(files):
    files["far"].insert(700, dict(files["far"][700]))


def lost(files):
    last = max(row["answer"]["line"] for row in files["old"] if "answer" in row)
    files["lines-running"] = "\n".join(files["lines-running"].splitlines()[:last - 1]) + "\n"


def lost_from_disk(files):
    kept = files["lines-started"].splitlines()[:900]
    files["lines-started"] = "\n".join(kept + [line(n, "guest-2") for n in range(901, 910)]) + "\n"


def torn(files):
    files["lines-started"] = files["lines-started"].replace("guest-1 1700000100", "guest-1 1700000101", 1)


def file_changed(files):
    files["blob"]["has"] = "cd"


def quiet_at_the_end(files):
    files["old"] = [row for row in files["old"] if row["ns"] < (HOME + 3) * S]


def early(files, n):
    """This answer of after the crash is put 20 ms after the order, where the Linux that is about to end still answers."""
    late = [row for row in files["old"] if "answer" in row and row["ns"] > BEGUN * S]
    late[n].update(ns=int(999.82 * S), asked=int(999.81 * S))


def first_back_early(files):
    """The next answer after it comes later, so only the one before it shows that its time goes back."""
    early(files, 0)


def last_early(files):
    early(files, -1)


def look_in_the_crash(files):
    at(files, "back")["ns"] = int(999.82 * S)


def look_before_the_move(files):
    at(files, "away")["ns"] = (AWAY + 3) * S


def look_after_the_next_step(files):
    at(files, "restarted")["ns"] = (HOME + 1) * S


def look_from_before_the_restart(files):
    at(files, "home")["ns"] = (HOME + 2) * S


def stops(files):
    files["stopped"] = "virtax refused to move the machine away: no\n"
    for name in ("moves", "reads", "started", "blob", "lines-running", "lines-started"):
        del files[name]


@pytest.mark.parametrize("change, fault", [
    (broken, "connection_ended"), (second_connection, "connection_ended"), (anew, "started_anew"), (another_run, "started_anew"),
    (backwards, "went_backwards"), (twice, "two_answered"), (wrong_page, "memory_wrong"), (wrong_piece, "memory_wrong"), (mute, "no_answer"),
    (elsewhere_by_word, "wrong_place"), (two_of_it, "not_once"), (nowhere, "not_once"), (folder_left, "left_behind"), (usual_start, "wrong_linux"),
    (not_restarted, "wrong_linux"), (unprotected, "not_ready"), (code_of_status, "not_ready"), (says_too_much, "not_ready"),
    (own_ended_early, "own_connection"), (own_twice, "own_connection"), (lost, "confirmed_lost"), (lost_from_disk, "confirmed_lost"),
    (torn, "disk_damaged"), (file_changed, "disk_damaged"), (quiet_at_the_end, "silent"), (stops, "stopped"),
    (first_back_early, "times_go_back"), (last_early, "times_go_back"), (look_in_the_crash, "look_out_of_time"),
    (look_before_the_move, "look_out_of_time"), (look_after_the_next_step, "look_out_of_time"),
    (look_from_before_the_restart, "look_out_of_time")])
def test_one_thing_wrong_has_its_name(change, fault):
    files = good()
    change(files)
    assert names(files) == {fault}


def test_the_machine_s_own_connection_may_outlive_the_restart():
    files = good()
    files["far"] += [dict(ns=int((1061 + n / 10) * S), of=50, line=[str(1610 + n), "guest-1"]) for n in range(300)]
    faults, notes, times = away.judge(files)
    assert faults == [] and times["own_went_on"] and any("went on after the restart" in note for note in notes)


def no_panic(files):
    del files["crash"]["panic"]


def silent_already(files):
    files["old"] = [row for row in files["old"] if not 998 * S < row["ns"] < 1001 * S]


@pytest.mark.parametrize("change, words", [(no_panic, "did not crash"), (silent_already, "no answer in the second before")])
def test_a_crash_that_met_nothing_shows_nothing(change, words):
    files = good()
    change(files)
    with pytest.raises(away.Incomplete, match=words):
        away.judge(files)


def test_a_machine_that_never_came_back_is_no_incomplete_round():
    files = good()
    files["old"] = [row for row in files["old"] if row["ns"] < BEGUN * S]
    stops(files)
    assert names(files) == {"stopped"}


def test_a_station_that_was_left_out_is_noticed():
    files = good()
    files["stages"] = [row for row in files["stages"] if row["stage"] != "restarted"]
    with pytest.raises(ValueError, match="the stations are"):
        away.judge(files)


def written(folder, files):
    """The files of a round as `run` leaves them, with their sums."""
    folder.mkdir()
    for name in (*away.FILES, *away.LATER, "crash.json", "stopped.txt"):
        stem, kind = name.rsplit(".", 1)
        if stem in files:
            had = files[stem]
            (folder / name).write_text(had if kind == "txt" else json.dumps(had) if kind == "json" else "".join(json.dumps(row) + "\n" for row in had))
    (folder / "faults.txt").write_text("")
    (folder / "key-scan.json").write_text('{"key_scan": "checked"}')
    sums = "".join(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n" for p in sorted(folder.iterdir()))
    (folder / "SHA256SUMS").write_text(sums)
    return folder


def test_a_folder_is_judged_from_its_files_alone(tmp_path):
    bad = good()
    wrong_page(bad)
    fine, faulty = written(tmp_path / "fine", good()), written(tmp_path / "faulty", bad)
    done = subprocess.run([sys.executable, "-I", str(Path(away.__file__)), "check", str(fine), str(faulty)], capture_output=True, text=True)
    assert done.returncode == 1 and "PASS fine\n" in done.stdout and "FAIL faulty: memory_wrong\n" in done.stdout
    (fine / "blob.json").write_text("{}")
    assert away.look(fine)[::2] == (2, "INCOMPLETE fine: blob.json was changed")


@pytest.mark.parametrize("name, words, code", [("broke_off.txt", "no second Linux\n", 2), ("faults.txt", "a triple fault\n", 3)])
def test_a_round_that_ended_before_or_whose_computer_failed_is_not_judged(tmp_path, name, words, code):
    folder = written(tmp_path / "one", good())
    (folder / name).write_text(words)
    (folder / "SHA256SUMS").write_text("")
    assert away.look(folder)[0] == code


def test_a_seed_gives_the_same_times_again_and_another_one_others(tmp_path):
    def times(seed):
        args = type("Args", (), dict(source="61", to="62", desk="63", plain=False, settle=0, seed=seed))
        one = away.Round(tmp_path, args)
        return one.age, one.rest
    assert times(7) == times(7) != times(8)
    assert all(low <= value <= high for seed in range(50) for value, (low, high) in zip(times(seed), (away.AGE, away.REST)))


COUNTED = Path(__file__).resolve().parents[2] / "results/away/ours-59704e324"


@pytest.mark.parametrize("name", ["ours-1", "ours-2", "ours-3"])
def test_an_answer_of_the_dying_linux_in_a_counted_round_is_refused(tmp_path, name):
    """In copies of the counted rounds. The round itself passes, and no copy does."""
    root = cluster_sum.unpack(COUNTED / f"{name}.tar.xz", tmp_path / "out", "meta.json")
    order = int(json.loads((root / "crash.json").read_text())["asked_ns"])
    then = order + S // 50

    def said(**files):
        copy = Path(shutil.copytree(root, tmp_path / "copy"))
        (copy / "key-scan.json").write_text('{"key_scan": "checked"}')
        for stem, rows in files.items():
            (copy / f"{stem}.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows))
        listed = [line.split("  ")[1] for line in (copy / "SHA256SUMS").read_text().splitlines()]
        (copy / "SHA256SUMS").write_text("".join(f"{hashlib.sha256((copy / file).read_bytes()).hexdigest()}  {file}\n" for file in listed))
        code, found, *_ = away.look(copy)
        shutil.rmtree(copy)
        return code, found

    old, stages = ([json.loads(line) for line in (root / f"{stem}.jsonl").read_text().splitlines()] for stem in ("old", "stages"))
    late = [n for n, row in enumerate(old) if row["ns"] > then]
    assert said() == (0, [])
    for n in late[1], late[len(late) // 2], late[-1]:
        assert said(old=[dict(row, ns=then) if i == n else row for i, row in enumerate(old)]) == (1, ["times_go_back"])
    for look in (row for row in stages if row["ns"] > order):
        assert said(stages=[dict(row, ns=then) if row is look else row for row in stages]) == (1, ["look_out_of_time"])
    code, found = said(old=[dict(row, ns=then) if i == late[0] else row for i, row in enumerate(old[:late[0] + 1])])
    assert code == 1 and "silent" in found
