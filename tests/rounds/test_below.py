# SPDX-License-Identifier: Apache-2.0
"""What below.py makes of the raw output."""
import io
import tarfile

import pytest

import below

STOP = 'round: stop {"me":"1","sent":2,"got":2}\n'


def line(number, missed, up):
    return f"1798135730767275368 n={number} me=1 bad_traps={missed} bad_blocks=0 up={up}\n"


def packed(folder, name, lines, console=STOP):
    with tarfile.open(folder / name, "w:xz") as archive:
        for file, text in (("far.txt", "".join(lines)), ("console.txt", console)):
            member = tarfile.TarInfo(f"a-round/{file}")
            member.size = len(text)
            archive.addfile(member, io.BytesIO(text.encode()))
    return folder / name


@pytest.mark.parametrize("missed, says", [
    ((0, 0, 0, 0), (0, None)),
    ((0, 0, 0, 1), (0, 250)),
    # What was missed before the crash is not missed again after it.
    ((0, 1, 1, 1), (1, None)),
    ((1, 1, 1, 2), (1, 250)),
])
def test_what_is_missed_after_the_crash_is_told_from_before(tmp_path, missed, says):
    ups = (0, 10_000_000, 900_000_000, 1_150_000_000)
    file = packed(tmp_path, "loose-1.tar.xz", [line(at + 1, *of) for at, of in enumerate(zip(missed, ups))])
    assert below.crashed(file) == says


def test_a_round_that_did_not_go_on_is_refused(tmp_path):
    file = packed(tmp_path, "loose-1.tar.xz", [line(1, 0, 0), line(2, 0, 1)])
    with pytest.raises(ValueError, match="nothing after its crash"):
        below.crashed(file)


def test_a_folder_without_runs_is_refused(tmp_path):
    with pytest.raises(ValueError, match="no run"):
        below.count(tmp_path)
