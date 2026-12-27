# SPDX-License-Identifier: Apache-2.0
"""A second panic while `raise grow` is at work (../chain/second-panic.sh), without a server."""
import gzip
import json
import lzma
from pathlib import Path
import re
import subprocess
import sys

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "chain"))
import chain  # noqa: E402
import second_panic  # noqa: E402

PANIC = "[  90.0] Kernel panic - not syncing: sysrq triggered crash\n"
SAYS = "<2>planted: protected: {}, loaded: {}\n"


def played(folder, step, **change):
    """The files of a play that came as it has to, but for what `change` says."""
    lost = step == "enough"
    its = dict(panics=2, planted=step, protected="no", loaded=0 if lost else 1, starts=2 if lost else 1, after="crashkernel=1G" if lost else "raise.boot=1 crashkernel=1G",
               held="\n".join(["LOST: the machine", "LOST: the connection that asks", "LOST: the connection that listens", "LOST"]) if lost else
               "\n".join(["HELD: the machine", "HELD: the connection that asks", "HELD: the connection that listens", "HELD"]), ended=0, file=7, came=7) | change
    text = "Linux version 7\n" + PANIC + SAYS.format("no", 0) + SAYS.format(its["protected"], its["loaded"]) + f"planted by a test: after the step {its['planted']}\n"
    (folder / "console-A.txt").write_text(text + PANIC * (its["panics"] - 1) + "Linux version 7\n")
    lines = ["start b1 p1 1", *(f"{one} {one} b1 p1 {one}.1 0 0" for one in range(1, its["file"] + 1)), *(f"say {one} {one} b1 p1 {one}.2 0 0" for one in range(1, 5)),
             *["start b2 p2 1"] * (its["starts"] - 1)]
    (folder / "numbers.txt.gz").write_bytes(gzip.compress("\n".join(lines).encode()))
    (folder / "second-count.txt").write_text(f"The connection that asks: {its['came']} lines, the last with the count {its['came']}, and 9 packets.\n"
                                             f"The connection that listens: 4 lines, the last with the count 4, and 9 packets.\n{its['held']}\n")
    (folder / "linux-after.txt").write_text(f"{its['after']}\n1\n")
    (folder / "row-ended-with.txt").write_text(f"{its['ended']}\n")
    return second_panic.judge(folder, step)


@pytest.mark.parametrize("step", ["enough", "loaded"])
def test_a_play_that_came_as_it_has_to_is_good(tmp_path, step):
    assert played(tmp_path, step) == []


@pytest.mark.parametrize("step, change, why", [
    ("enough", {"panics": 1}, "panicked 1 times and not 2"),
    ("enough", {"planted": "place"}, "no word of a panic planted after the step enough"),
    ("enough", {"protected": "yes"}, "called itself protected while raise grow was at work"),
    ("enough", {"loaded": 1}, "a next second Linux was loaded before the second panic"),
    ("enough", {"after": "raise.boot=1"}, "did not restart as any computer does"),
    ("enough", {"starts": 1}, "the machine started 1 times and not twice"),
    ("enough", {"held": "LOST: the machine\nLOST"}, "not all three were lost"),
    # A caller has a line that the machine's disk has not.
    ("enough", {"came": 8}, "1 of 8 lines that came to the connection that asks are not in the machine's file"),
    ("enough", {"came": 0}, "0 of 0 lines"),
    ("enough", {"ended": 1}, "the row ended with 1"),
    ("loaded", {"loaded": 0}, "no next second Linux was loaded before the second panic"),
    ("loaded", {"after": "crashkernel=1G"}, "the server restarted, although a second Linux was loaded"),
    ("loaded", {"starts": 2}, "the machine started 2 times and not once"),
    ("loaded", {"held": "HELD: the machine\nLOST: the connection that asks\nHELD: the connection that listens\nLOST"}, "one connection was held and the other one was not"),
    ("loaded", {"held": "LOST: the machine\nLOST: the connection that asks\nLOST: the connection that listens\nLOST"}, "the machine did not go on"),
    ("loaded", {"panics": 3}, "panicked 3 times and not 2"),
    # A yes before the next one is loaded is none, in the control too.
    ("loaded", {"protected": "yes", "loaded": 0}, "called itself protected while raise grow was at work"),
])
def test_each_thing_that_came_otherwise_is_named(tmp_path, step, change, why):
    wrong = played(tmp_path, step, **change)
    assert any(why in one for one in wrong), wrong


def test_nothing_is_taken_away_before_a_planted_crash(monkeypatch):
    """In a control the next second Linux is taken out. Here it is loaded, and only the panic that is planted comes too early for one."""
    orders = []
    monkeypatch.setattr(chain, "on", lambda n, *words: orders.append(words[0]) or "4")
    for planted in (True, False):
        row = chain.Row.__new__(chain.Row)
        row.args, row.crashed, row.n = chain.argparse.Namespace(what="control", rounds=1, planted=planted), [], "3"
        row.loaded, row.caller = lambda: ([], True, 20.0), chain.argparse.Namespace(own=chain.argparse.Namespace(count=5))

        def falls(n, processor):
            assert row.args.what == "control"
            raise chain.Loss("the connection that asks ended")
        row.falls = falls
        with pytest.raises(chain.Loss):
            row.round(1, 0, 1)
    assert orders == ["nproc", "nproc", chain.LEAVES_OUT]


def wrapped(tmp_path, step):
    """The program that plant.sh puts in the place of `raise`, with stand-ins for the two that it calls."""
    text = (HERE.parent / "chain/plant.sh").read_text().split("<<'WRAP'\n")[1].split("\nWRAP\n")[0] + "\n"
    for old, new in (("/usr/lib/raise/", f"{tmp_path}/"), ("/keep/raise/", f"{tmp_path}/"), ("sync -f /keep", "true"), ("/dev/kmsg", f"{tmp_path}/kmsg"), ("/sys/kernel/kexec_crash_loaded", f"{tmp_path}/loaded"), ("/proc/sysrq-trigger", f"{tmp_path}/trigger")):
        assert old in text
        text = text.replace(old, new)
    for name, body in (("raise", text), ("raise.installed", f'#!/bin/sh\necho "installed $*" >> {tmp_path}/calls\n[ "$1" != loaded ]\n'),
                       ("raise.crash-at", f'#!/bin/sh\nsleep 0.3\necho "crash at $RAISE_CRASH_AT: $*" >> {tmp_path}/calls\nkill $(cat {tmp_path}/says) 2> /dev/null\n')):
        (tmp_path / name).write_text(body.replace("says=$!", f"says=$!\n    echo $says > {tmp_path}/says"), newline="\n")
        (tmp_path / name).chmod(0o755)
    (tmp_path / "loaded").write_text("0\n")
    if step:
        (tmp_path / "plant").write_text(f"{step}\n")

    def call(*words):
        return subprocess.run([tmp_path / "raise", *words], capture_output=True, text=True, timeout=20).returncode
    return call


def test_only_the_first_raise_grow_is_the_one_that_crashes(tmp_path):
    call = wrapped(tmp_path, "enough")
    assert call("status") == 0 and call("grow", "--early") == 0 and call("grow", "--early") == 0
    calls = [one for one in (tmp_path / "calls").read_text().splitlines() if one != "installed loaded"]
    assert calls == ["installed status", "crash at enough: grow --early", "installed grow --early"]
    said = (tmp_path / "kmsg").read_text()
    assert "<2>planted: protected: no, loaded: 0" in said
    assert "after \"enough\" this Linux panics\nloaded then: 0" in (tmp_path / "planted.txt").read_text()


def test_the_control_lets_the_installed_program_do_all_of_it_first(tmp_path):
    call = wrapped(tmp_path, "loaded")
    # Nothing is loaded afterwards: then there is no panic, and the play says that it has seen one only.
    assert call("grow", "--early") == 0 and not (tmp_path / "trigger").exists()
    (tmp_path / "plant").write_text("loaded\n")
    (tmp_path / "loaded").write_text("1\n")
    call("grow", "--early")
    calls = [one for one in (tmp_path / "calls").read_text().splitlines() if one != "installed loaded"]
    assert calls == ["installed grow --early"] * 2 and (tmp_path / "trigger").read_text() == "c\n"
    assert "<2>planted by a test: after the step loaded" in (tmp_path / "kmsg").read_text()


def test_both_connections_may_be_lost_while_the_networks_list_is_not_there_yet(tmp_path):
    assert played(tmp_path, "loaded", ended=1, held="HELD: the machine\nLOST: the connection that asks\nLOST: the connection that listens\nLOST") == []


PAGE = HERE.parents[1] / "results/again/second-panic"


def test_the_page_says_what_its_files_say(capsys):
    text = " ".join((PAGE / "README.md").read_text().split())
    assert second_panic.judge(PAGE / "none-waits", "enough") == [] and second_panic.judge(PAGE / "one-waits", "loaded") == []
    said = capsys.readouterr().out
    assert "1,083 and 557 lines came to the callers, 0 of them are not in its file; the machine LOST, the connection that asks LOST, the connection that listens LOST" in said
    assert "1,158 and 597 lines came to the callers, 0 of them are not in its file; the machine HELD, the connection that asks LOST, the connection that listens LOST" in said
    table = [[cell.strip() for cell in line.strip("|").split("|")] for line in (PAGE / "README.md").read_text().splitlines() if line.startswith("| ")]
    for column, name, lines, words in ((1, "none-waits", 1640, 18), (2, "one-waits", 1755, 62)):
        folder, cells = PAGE / name, {row[0]: row[column] for row in table}
        first, second = (int(line.split()[0]) for line in (folder / "panics.txt").read_text().splitlines())
        assert cells["The second panic came"].startswith(f"{(second - first) / 1e9:.1f} s after the first")
        between = second_panic.console((folder / "console-A.txt").read_text(errors="replace"))[0]
        assert between.count("protected: no") == words and "protected: yes" not in between
        assert f"{words} of {words} times" in cells['"Protected" on the console between both panics']
        assert cells["Lines that came to the callers and are not in the machine's file"] == f"0 of {lines:,}"
        # When each line came. The first one after a panic was on its way already.
        came = [[int(line.split()[at]) for line in lzma.open(folder / f"{which}.txt.xz", "rt").read().splitlines() if line.split()[2].isdigit() and len(line.split()) > 9]
                for which, at in (("asks", 1), ("listens", 1))]
        after = [sum(first + 10**9 < at < second for at in one) for one in came]
        assert f"{after[0]} and {after[1]} lines came" in cells["Between both panics"], after
        assert f"load average: {cells['Load of the computer under it, at the start']}" in (folder / "server.txt").read_text()
    assert between.count("loaded: 1") == 2 and "In the last 2 of them" in text and "85" in re.search(r"never came, 1 times: (\d+)", (folder / "second-count.txt").read_text())[1]
    why = (folder / "last-linux.txt").read_text()
    for words in ("the machines go on without their network until virtax makes it anew", "the network did not come back with it"):
        assert words in " ".join(why.split()) and words in text.replace('" ', '"')
    assert (folder / "row-ended-with.txt").read_text() == "1\n"
    one = second_panic.console((PAGE / "first-try/console-A.txt").read_text(errors="replace"))
    assert len(one) == 1 and "raise itself is of another build" in (PAGE / "first-try/last-linux.txt").read_text()
    assert "protected again after 14.0 s" in (PAGE / "first-try/rounds.txt").read_text()
    protected = [json.loads(line)["after_panic_ms"]["protected"] for line in (PAGE.parent / "ten/rounds.jsonl").read_text().splitlines()]
    assert f"it took {min(protected) / 1000:.1f} to {max(protected) / 1000:.1f} s in" in text


def test_a_yes_right_after_the_next_one_is_loaded_is_good(tmp_path):
    assert played(tmp_path, "loaded", protected="yes") == []


def test_without_a_plant_every_call_goes_to_the_installed_program(tmp_path):
    call = wrapped(tmp_path, None)
    assert call("grow") == 0 and call("loaded") == 1
    assert (tmp_path / "calls").read_text().splitlines() == ["installed grow", "installed loaded"]
