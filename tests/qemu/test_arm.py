"""What raise/install/arm.sh keeps of the crashes on the server's own drive: nothing of it may get lost on the way."""
from pathlib import Path
import fcntl
import json
import os
import re
import subprocess

import pytest

ARM = Path(__file__).resolve().parents[2] / "raise/install/arm.sh"
FIRST, SECOND = (json.dumps({"boot": boot}) + "\n" for boot in ("a", "b"))


@pytest.fixture
def server(tmp_path):
    """The files of a server that has seen one crash before, and now another one."""
    for folder in ("keep/raise", "var/lib/raise", "run/raise"):
        (tmp_path / folder).mkdir(parents=True)
    (tmp_path / "var/lib/raise/wakes.jsonl").write_text(FIRST)
    (tmp_path / "keep/raise/wakes.jsonl").write_text(SECOND)
    (tmp_path / "keep/raise/went.json").write_text(SECOND)
    (tmp_path / "keep/raise/words.json").write_text(SECOND)
    return tmp_path


def remember(server, broken=None):
    """Calls it, and one program that it uses can end with an error each time."""
    programs = server / "programs"
    programs.mkdir(exist_ok=True)
    if broken:
        (programs / broken).write_text("#!/bin/sh\nexit 2\n")
        (programs / broken).chmod(0o755)
    # The body of this function is a block or a subshell.
    text = re.search(r"^remember\(\) [{(]\n.*?^[)}]", ARM.read_text(), re.M | re.S).group()
    # The paths of the script are those of the server that runs, so they are put below this folder.
    return subprocess.Popen(["bash", "-euo", "pipefail", "-c", f"umask 022\n{text}\nremember"],
                            env=os.environ | {"SEEN": str(server), "PATH": f"{programs}:{os.environ['PATH']}"},
                            stdout=subprocess.PIPE, text=True)


def test_the_new_lines_come_behind_the_old_ones(server):
    copies = server / "var/lib/raise"
    for _ in range(2):
        assert remember(server).wait(60) == 0
        assert (copies / "wakes.jsonl").read_text() == FIRST + SECOND
        assert (copies / "went.json").read_text() == SECOND
        assert (copies / "words.json").read_text() == SECOND
        assert sorted(file.name for file in copies.iterdir()) == ["wakes.jsonl", "went.json", "words.json"]


def test_a_line_that_was_cut_off_takes_no_other_with_it(server):
    (server / "var/lib/raise/wakes.jsonl").write_text(FIRST + '{"boot": "to')
    (server / "keep/raise/wakes.jsonl").write_text(SECOND.rstrip())
    for _ in range(2):
        assert remember(server).wait(60) == 0
        assert (server / "var/lib/raise/wakes.jsonl").read_text() == FIRST + '{"boot": "to\n' + SECOND


@pytest.mark.parametrize("file", ["went.json", "words.json"])
def test_an_empty_file_does_not_replace_what_is_known(server, file):
    held = server / "var/lib/raise" / file
    held.write_text(FIRST)
    (server / "keep/raise" / file).write_text("")
    assert remember(server).wait(60) == 0
    assert held.read_text() == FIRST


@pytest.mark.parametrize("folder", ["var/lib/raise", "keep/raise"])
def test_a_history_that_cannot_be_read_is_not_replaced(server, folder):
    # The kernel answers a read of this one with an error, as a drive does with a bad block.
    bad = server / folder / "wakes.jsonl"
    bad.unlink()
    bad.symlink_to("/proc/self/mem")
    held = server / "var/lib/raise/wakes.jsonl"
    before = os.readlink(held) if held.is_symlink() else held.read_text()
    asked = remember(server)
    assert "could not be copied" in asked.communicate(timeout=60)[0] and asked.returncode == 1
    assert before == (os.readlink(held) if held.is_symlink() else held.read_text())


@pytest.mark.parametrize("program", ["ls", "grep", "cat", "awk", "cmp", "cp", "rm", "chmod", "sync", "mv", "flock"])
def test_a_program_that_fails_loses_nothing(server, program):
    copies = server / "var/lib/raise"
    # The history is as it has to be already, so that those behind it get their turn.
    (copies / "wakes.jsonl").write_text(FIRST + SECOND)
    for name in ("went.json", "words.json"):
        (copies / name).write_text(FIRST)
    ended = remember(server, program).wait(60)
    assert (copies / "wakes.jsonl").read_text() == FIRST + SECOND
    now = {(copies / name).read_text() for name in ("went.json", "words.json")}
    assert now <= {FIRST, SECOND}
    # `grep` is not asked any more, and without `cmp` a file is replaced by the same one.
    assert ended == (0 if program in ("grep", "cmp") else 1)


def test_only_one_writes_at_a_time(server):
    with open(server / "run/raise/remember.lock", "w") as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        asked = remember(server)
        with pytest.raises(subprocess.TimeoutExpired):
            asked.wait(2)
        assert (server / "var/lib/raise/wakes.jsonl").read_text() == FIRST
    assert asked.wait(60) == 0
    assert (server / "var/lib/raise/wakes.jsonl").read_text() == FIRST + SECOND


def test_the_copies_are_for_root_alone_as_the_kept_ones_are(server):
    copies = [server / "var/lib/raise" / name for name in ("wakes.jsonl", "went.json", "words.json")]
    copies[0].chmod(0o644)
    assert remember(server).wait(60) == 0
    assert [file.stat().st_mode & 0o777 for file in copies] == [0o600, 0o600, 0o600]
    # One that an earlier version wrote, and nothing new comes.
    copies[1].chmod(0o644)
    assert remember(server).wait(60) == 0
    assert copies[1].stat().st_mode & 0o777 == 0o600


def test_nobody_else_reads_them_when_the_copy_fails(server):
    copies = server / "var/lib/raise"
    # What an earlier version wrote, and what it had begun when it was ended.
    kept = ("wakes.jsonl", "went.json", "words.json")
    for name in (*kept, *(f"{name}.new" for name in kept)):
        (copies / name).write_text(FIRST)
        (copies / name).chmod(0o644)
    assert remember(server, "sync").wait(60) == 1
    assert {file.name: file.stat().st_mode & 0o777 for file in copies.iterdir() if file.stat().st_mode & 0o077} == {}
    assert (copies / "wakes.jsonl").read_text() == FIRST


@pytest.mark.parametrize("told, reasons", [
    ("LEFT OUT: a\nNOT PROTECTED: b\nNOTE: c\nNOT PROTECTED: d\n", "NOT PROTECTED: b\nNOT PROTECTED: d\n"),
    ("NOTE: c\n", "NOT PROTECTED: raise-net status does not say what is wrong\n"),
])
def test_only_the_reasons_of_the_network_are_written_down(tmp_path, told, reasons):
    program = tmp_path / "raise-net"
    (tmp_path / "told").write_text(told)
    program.write_text(f"#!/bin/sh\ncat {tmp_path}/told\nexit 1\n")
    program.chmod(0o755)
    loop = re.search(r"^  until said=.*?^  done$", ARM.read_text(), re.M | re.S).group()
    text = f'fail() {{ echo "$2"; exit 1; }}\nlib={tmp_path} end=0\n{loop}'
    done = subprocess.run(["bash", "-euo", "pipefail", "-c", text], capture_output=True, text=True, timeout=60)
    assert (done.returncode, done.stdout) == (1, reasons)


HERE, OTHER = "7.0.0-56-generic", "7.0.0-44-generic"


def image(tmp_path, release, broken=None):
    """Makes the image for another Linux of this server, with programs that only write down how they were called."""
    lib = tmp_path / "raise"
    lib.mkdir()
    (tmp_path / "modules" / OTHER).mkdir(parents=True)
    makes = {"net-image.sh": 'mkdir "$4"', "raise-next": "echo one_driver", "build.sh": 'echo new > "$4"'}
    for name, does in makes.items():
        (lib / name).write_text(f'#!/usr/bin/env bash\necho "{name} $*" >> {lib}/called\n'
                                f'{"echo no; exit 3" if name == broken else does}\n')
        (lib / name).chmod(0o755)
    (lib / f"second-{HERE}.img").write_text("loaded")
    script = ARM.read_text()
    parts = [re.search(rf"^{name}\(\) {{\n.*?^}}", script, re.M | re.S).group() for name in ("make_image", "image")]
    text = "\n".join([f"lib={lib} release={HERE}", *parts, f"image {release}"]).replace("/lib/modules/", f"{tmp_path}/modules/")
    done = subprocess.run(["bash", "-euo", "pipefail", "-c", text], capture_output=True, text=True, timeout=60)
    images = {path.name: path.read_text() for path in lib.glob("second-*.img")}
    called = (lib / "called").read_text().splitlines() if (lib / "called").exists() else []
    assert not list(lib.glob("new.*"))
    return done, images, called


def test_the_image_for_another_linux_has_nothing_of_this_one(tmp_path):
    done, images, called = image(tmp_path, OTHER)
    assert done.returncode == 0, done.stdout + done.stderr
    assert images == {f"second-{HERE}.img": "loaded", f"second-{OTHER}.img": "new\n"}
    # Both parts that hold modules are told for which Linux. In the network's part they were those of the running one once.
    net, _, build = called
    assert f"--kernel {OTHER}" in net and f"--kernel {OTHER}" in build and "--driver one_driver" in build
    assert HERE not in "".join(called)


@pytest.mark.parametrize("release,broken,why", [
    ("7.0.0-99-generic", None, "there are no modules for Linux 7.0.0-99-generic"),
    (OTHER, "net-image.sh", "the network's part of the second Linux cannot be made: no"),
    (OTHER, "raise-next", "no"), (OTHER, "build.sh", "the second Linux' image cannot be made: no")])
def test_an_image_that_cannot_be_made_leaves_the_one_that_is_loaded(tmp_path, release, broken, why):
    done, images, _ = image(tmp_path, release, broken)
    assert done.returncode == 1 and done.stdout.strip().endswith(why), done.stdout + done.stderr
    assert images == {f"second-{HERE}.img": "loaded"}
