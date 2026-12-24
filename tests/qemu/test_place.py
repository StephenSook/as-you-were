"""The words for the place of the second Linux (raise/install/place.sh), on the memory of servers of several sizes."""
import pathlib
import re
import subprocess

import pytest

PLACE = pathlib.Path(__file__).parents[2] / "raise" / "install" / "place.sh"
GIB = 1 << 30
# QEMU's two boards: the first has 2 GiB below 4 GiB, the second 3.
BELOW = {"q35": 2, "pc": 3}
# Where GRUB put the first files of an Ubuntu server.
FILES = "[    0.000000] RAMDISK: [mem 0x31f6f000-0x34faefff]\n"


def server(folder, board, gib, files=FILES):
    (folder / "proc").mkdir()
    (folder / "proc" / "iomem").write_text(
        f"00001000-0009fbff : System RAM\n00100000-{BELOW[board] * GIB - 0x20001:08x} : System RAM\n"
        f"  01000000-023fffff : Kernel code\n{4 * GIB:x}-{(4 + gib - BELOW[board]) * GIB - 1:x} : System RAM\n"
    )
    (folder / "dmesg").write_text(files)
    return folder


def place(root, *what):
    return subprocess.run(["bash", str(PLACE), *map(str, what)], env={"PATH": "/usr/bin:/bin", "SEEN": str(root)},
                          capture_output=True, text=True, check=False)


def words(root, mib, kept=2):
    said = place(root, "second", mib, hex(4 * GIB), kept * GIB)
    assert said.returncode == 0, said.stderr
    line, chance = said.stdout.splitlines()
    pieces = {end: int(size) for size, end in re.findall(r"crashkernel=(\d+)M(,high|,low|)(?: |$)", line)}
    return pieces, *map(int, chance.split())


@pytest.mark.parametrize(("board", "gib"), [("q35", 6), ("pc", 6), ("q35", 7), ("pc", 7), ("q35", 8)])
def test_two_pieces_fail_less_often_where_one_can_fail(tmp_path, board, gib):
    pieces, one, two = words(server(tmp_path, board, gib), 2048)
    assert set(pieces) == {",high", ",low"} and sum(pieces.values()) == 2048
    assert 0 <= two < one


@pytest.mark.parametrize(("board", "gib"), [("pc", 8), ("q35", 16), ("pc", 64)])
def test_a_server_where_one_piece_always_fits_gets_one(tmp_path, board, gib):
    assert words(server(tmp_path, board, gib), 2048) == ({"": 2048}, 0, 0)


def test_the_lower_piece_is_no_larger_than_it_has_to_be(tmp_path):
    pieces, _, two = words(server(tmp_path, "q35", 8), 2048)
    assert pieces[",low"] == 256 and two == 0


def test_the_upper_piece_holds_all_that_is_loaded(tmp_path):
    pieces, _, _ = words(server(tmp_path, "pc", 6, files=""), 2048)
    assert pieces[",high"] >= 512


def test_the_first_files_of_the_system_are_in_the_way(tmp_path):
    (tmp_path / "with").mkdir()
    (tmp_path / "without").mkdir()
    _, one_with, _ = words(server(tmp_path / "with", "pc", 7), 2048)
    _, one_without, _ = words(server(tmp_path / "without", "pc", 7, files=""), 2048)
    assert one_with > one_without


def test_the_kept_areas_lie_above_4_gib_on_a_border(tmp_path):
    root = server(tmp_path, "q35", 8)
    assert place(root, "areas", 2).stdout == "0x100000000\n"
    assert place(root, "areas", 6).stdout == "0x100000000\n"
    said = place(root, "areas", 7)
    assert (said.returncode, said.stdout) == (1, "")


def test_memory_that_cannot_be_read_is_no_answer(tmp_path):
    (tmp_path / "proc").mkdir()
    # What a person without rights reads.
    (tmp_path / "proc" / "iomem").write_text("00000000-00000000 : System RAM\n00000000-00000000 : System RAM\n")
    for what in (("areas", 2), ("second", 2048, "0x100000000", 2 * GIB)):
        said = place(tmp_path, *what)
        assert said.returncode == 1 and "cannot be read" in said.stderr and not said.stdout


@pytest.mark.parametrize("what", [(), ("second", 2048), ("areas", 0), ("second", 2048, "100", 5), ("other", 1)])
def test_wrong_words_change_nothing(tmp_path, what):
    said = place(server(tmp_path, "q35", 8), *what)
    assert said.returncode == 2 and "Usage" in said.stderr
