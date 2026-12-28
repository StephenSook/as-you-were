# SPDX-License-Identifier: Apache-2.0
"""How missed_freeze.py tells a round in which the cluster missed a closed part from one in which it did not, and what it counts then."""
import copy
import json
from pathlib import Path
import subprocess
import sys
import zlib

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import elsewhere  # noqa: E402
import missed_freeze  # noqa: E402
import missed_freeze_aim as aim  # noqa: E402
import move_crash  # noqa: E402

S = 1_000_000_000
HELD, CLOSED = 1000.0, 1000.02  # By the clock of the machine's server.


def line(number, boot="one"):
    said = f"{number} {boot} {number}.000"
    return f"{said} {zlib.crc32(said.encode()):08x}"


def answer(at, number, boot="one"):
    return dict(ns=at, asked=at - 1000, answer=dict(q=number, boot=boot, line=number, mark=line(number, boot).split()[3]))


def says(at, frozen="v-0", live="v-1"):
    return (f"{at:.6f} virtax-worker[7]: 2026 \x1b[32m INFO\x1b[0m a volume's live layer is frozen \x1b[3mvolume\x1b[0m\x1b[2m=\x1b[0mdsk_a "
            f"\x1b[3mfrozen\x1b[0m\x1b[2m=\x1b[0m{frozen} \x1b[3mlive\x1b[0m\x1b[2m=\x1b[0m{live} \x1b[3mend\x1b[0m\x1b[2m=\x1b[0m4096")


def whole(then="programs"):
    """A round as it should be: 10 lines before the control nodes stood at 10 s, 100 in the new part, and the crash at 30 s."""
    old = [answer(s * S, s) for s in range(1, 10)] + [answer(11 * S + n * S // 10, 10 + n) for n in range(100)]
    return dict(meta=dict(then=then), closed=says(900.0, "v-x", "v-0") + "\n" + says(CLOSED) + "\n", old=old, new=[],
                aim=[dict(ns=9 * S, server="a", switches=HELD - 0.005), *(dict(ns=10 * S, server=name, held=True) for name in ("60", "61", "62")),
                     dict(ns=10 * S, server="a", all_held=HELD)],
                steps=[dict(ns=30 * S, what="then"), dict(ns=40 * S, what="the control nodes go on")],
                reads=dict(started=60 * S), started=dict(boot="two"),
                **{"storage-after": f"1031.0 virtax-worker[8]: {missed_freeze.GOES_ON}, told frozen again",
                   "lines-started": "".join(line(n) + "\n" for n in range(1, 110))})


def test_a_round_with_every_line_is_right():
    faults, notes, numbers = missed_freeze.judge(whole())
    assert faults == []
    assert (numbers["lost_started"], numbers["confirmed"], numbers["closed_after_held_ms"]) == (0, 109, 20.0)
    assert numbers["lines_in_the_new_part"] == 99, "the one that was being written as the part was closed is not counted"
    assert any("did not hear of it" in note and "nothing" not in note for note in notes)


def test_the_lines_of_the_new_part_are_missing():
    files = whole()
    files["lines-started"] = "".join(line(n) + "\n" for n in range(1, 12))
    files["storage-after"] = "1031.0 virtax-worker[8]: a layer's log was read back"
    faults, notes, numbers = missed_freeze.judge(files)
    assert [name for name, _ in faults] == ["confirmed_lost"]
    assert numbers["lost_started"] == 98
    assert any("says nothing" in note for note in notes)


def test_a_round_with_a_move_before_it_needs_that_move():
    files = whole()
    files["meta"]["moved"] = True
    for moves in ([], [dict(name="away", code=0)], [dict(name="to the first server", code=1)]):
        with pytest.raises(elsewhere.Incomplete, match="no live move"):
            missed_freeze.judge(dict(files, moves=moves))
    moved = dict(name="to the first server", code=0)
    said = f"1031.0 virtax-worker[8]: {missed_freeze.ANOTHERS}: what was written here"
    faults, notes, _ = missed_freeze.judge(dict(files, moves=[moved], **{"storage-after": said}))
    assert faults == [] and "the storage server says that another server had the disk" in notes


def test_zeros_in_the_file_are_a_damaged_disk():
    files = whole()
    files["lines-started"] = "".join(line(n) + "\n" for n in range(1, 12)) + "\0" * 4096
    assert "disk_damaged" in [name for name, _ in missed_freeze.judge(files)[0]]


@pytest.mark.parametrize("change, why", [
    (lambda f: f.update(aim=[row for row in f["aim"] if "all_held" not in row]), "did not all stand"),
    (lambda f: f.update(aim=[row for row in f["aim"] if row["server"] != "62"]), "the control node of 62"),
    (lambda f: f.update(closed=says(HELD - 0.002)), "the cluster may have heard"),
    (lambda f: f.update(closed=says(900.0)), "closed 0 parts"),
    (lambda f: f.update(closed=says(CLOSED) + "\n" + says(CLOSED + 1, "v-1", "v-2")), "closed 2 parts"),
    (lambda f: f.update(old=f["old"][:20]), "lines were confirmed in the new part"),
    (lambda f: f["steps"].reverse() or f["steps"][0].update(ns=20 * S), "too soon"),
    (lambda f: f.update(steps=f["steps"][:1]), "too soon"),
])
def test_a_round_that_did_not_make_the_fault_does_not_count(change, why):
    files = copy.deepcopy(whole())
    change(files)
    with pytest.raises(elsewhere.Incomplete, match=why):
        missed_freeze.judge(files)


def test_a_machine_that_does_not_start_is_a_fault():
    files = whole("restart")
    del files["started"], files["reads"]["started"], files["lines-started"]
    assert [name for name, _ in missed_freeze.judge(files)[0]] == ["does_not_start"]
    assert [name for name, _ in missed_freeze.judge(dict(files, stopped="Incomplete: the machine is stopped: not within 60 s"))[0]] == ["does_not_start"]


def test_a_machine_that_was_not_started_again_shows_nothing():
    with pytest.raises(ValueError, match="not started again"):
        missed_freeze.judge(dict(whole(), started=dict(boot="one")))


@pytest.mark.parametrize("then, faults", [("programs", ["connection_ended"]), ("linux", ["connection_ended"]), ("restart", []), ("stopped", [])])
def test_the_connection_has_to_outlive_only_what_leaves_the_machine_running(then, faults):
    files = whole(then)
    files["old"].append(dict(ns=35 * S, error="ConnectionError: closed by the other side"))
    assert [name for name, _ in missed_freeze.judge(files)[0]] == faults


def test_the_verdict_is_read_from_the_folder(tmp_path):
    folder, files = tmp_path / "1-programs", whole()
    folder.mkdir()
    for stem, said in files.items():
        kind = "txt" if isinstance(said, str) else "json" if isinstance(said, dict) else "jsonl"
        text = said if kind == "txt" else json.dumps(said) if kind == "json" else "".join(json.dumps(row) + "\n" for row in said)
        (folder / f"{stem}.{kind}").write_text(text)
    (folder / "faults.txt").write_text("\n")
    (folder / "searched.txt").write_text("nothing\n")
    elsewhere.sums(folder)
    code, _, words, _ = missed_freeze.look(folder)
    assert code == 2 and "key" in words, "a folder that was not searched for keys is judged by nobody"
    (folder / "old.jsonl").write_text("")
    assert "was changed" in missed_freeze.look(folder)[2]


# ---- What runs in the servers.

def journal(*texts):
    """A journal's file: its header has the place of the last object at 136."""
    data = bytearray(272)
    for text in texts:
        data += b"MESSAGE=" + text + b"\0"
    data[136:144] = len(data).to_bytes(8, "little")
    return bytes(data)


def test_the_word_comes_with_the_line_of_this_machine_alone():
    said = b"\x1b[32m INFO\x1b[0m moving the machine: it is held still \x1b[3mid\x1b[0m\x1b[2m=\x1b[0mmch_a"
    text, end = aim.written(journal(b"else", said), 272)
    assert aim.switches("mch_a", text) and not aim.switches("mch_b", text)
    assert aim.written(journal(b"else", said), end)[0] == b""


def test_the_line_is_the_one_that_the_worker_writes():
    source = Path(__file__).resolve().parents[2] / "virtax/worker"
    assert aim.SWITCHES.decode() in (source / "bin/src/work.rs").read_text()
    assert missed_freeze.ANOTHERS in (source / "storage/src/keep.rs").read_text()
    engine = (source / "storage/src/engine/engine.rs").read_text()
    assert missed_freeze.CLOSED in engine
    assert missed_freeze.GOES_ON in engine


def test_a_control_node_stands_when_linux_says_so(tmp_path):
    (tmp_path / "7").mkdir()
    for state, stands in (("T", True), ("S", False), ("R", False)):
        (tmp_path / "7/stat").write_text(f"7 (virtax) T (x) {state} 1 7 7 0")
        assert aim.stands(7, tmp_path) is stands


def test_all_of_them_have_to_say_that_they_stand():
    class Door:
        said = iter([b"60", b"61", b"61", b"62"])

        def recv(self, _):
            return next(self.said)
    told = []
    aim.answers(Door(), 3, lambda **more: told.append(more))
    assert list(told[0]) == ["all_held"] and next(Door.said, None) is None


# ---- The setting of the worker.

def test_the_setting_comes_and_goes(tmp_path, monkeypatch):
    toml = tmp_path / "worker.toml"
    before = '[common]\nname = "x"\n\n[own]\nname = "worker-1"\n'
    toml.write_text(before)

    def on(_, command, seconds=60):
        if command.startswith("systemctl is-active"):
            return "active\n"
        said = subprocess.run(["bash", "-c", command.replace("/etc/virtax/worker.toml", str(toml)).replace("systemctl restart virtax-worker", "true")],
                              capture_output=True, text=True, check=True)
        return said.stdout
    monkeypatch.setattr(missed_freeze, "on", on)
    one = object.__new__(missed_freeze.Round)
    one.source, one.meta, one.health = "61", dict(a=dict(worker="worker-1")), lambda _: "alive"
    one.setting(True)
    assert toml.read_text() == before.replace("[own]\n", f"[own]\n{missed_freeze.SETTING}\n")
    with pytest.raises(elsewhere.Incomplete, match="stands 2 times"):
        one.setting(True)
    one.setting(False)
    assert toml.read_text() == before


def test_the_control_nodes_are_let_go_once_and_that_of_the_machines_server_last(monkeypatch):
    asked = []
    monkeypatch.setattr(missed_freeze, "on", lambda server, command, seconds: asked.append(server))
    one = object.__new__(missed_freeze.Round)
    one.source, one.held, one.note = "61", True, lambda _: None
    one.free()
    one.free()
    assert asked == ["60", "62", "61"]


def test_both_programs_are_killed_and_no_monitor_and_the_control_nodes_go_on_only_then(monkeypatch):
    said, asked = iter(["7\n8\n", "", "0\n8\n", "0\n0\n", "17\n0\n", "17\n18\n"]), []

    def on(_, command, seconds=60):
        asked.append(command.split()[1])
        return next(said)

    class Stop(Exception):
        pass

    def left_alone(_):
        raise Stop
    monkeypatch.setattr(missed_freeze, "on", on)
    monkeypatch.setattr(missed_freeze.time, "sleep", lambda seconds: left_alone(seconds) if seconds == missed_freeze.LEFT_ALONE else None)
    one = object.__new__(missed_freeze.Round)
    one.source, one.then, one.old = "61", "programs", type("Old", (), dict(ended="closed", at_ns=0))
    one.note, one.free = lambda *_, **__: None, lambda: asked.append("free")
    with pytest.raises(Stop):
        one.trip("worker-1", "boot")
    assert asked == ["show", "kill", "show", "show", "free", "show", "show"]


def test_it_builds_on_the_round_of_a_move():
    assert issubclass(missed_freeze.Round, move_crash.Round)
