"""raise/install/names.sh, which udev waits for while a drive has no name: it finds what is there, and it ends in time."""
from pathlib import Path
import subprocess
import threading
import time

NAMES = Path(__file__).resolve().parents[2] / "raise/install/names.sh"
BLKID = "/usr/sbin/blkid"


def ask(drive, blkid=BLKID):
    """How it ended, what it said, and how many seconds that took."""
    text = NAMES.read_text()
    assert text.count(BLKID) == 1
    begun = time.monotonic()
    done = subprocess.run(["bash", "-c", text.replace(BLKID, str(blkid)), "names.sh", str(drive)],
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, timeout=60)
    return done.returncode, done.stdout, time.monotonic() - begun


def test_a_file_system_that_comes_in_the_meantime_is_found(tmp_path):
    made, drive = tmp_path / "made", tmp_path / "drive"
    for file in (made, drive):
        file.write_bytes(bytes(8 << 20))
    subprocess.run(["mkfs.ext4", "-q", "-L", "BOOT", made], check=True)
    assert ask(made)[:2] == ask(made)[:2] and "ID_FS_LABEL=BOOT\n" in ask(made)[1]
    beside = threading.Timer(1, lambda: drive.write_bytes(made.read_bytes()))
    beside.start()
    ended, said, took = ask(drive)
    beside.join()
    assert ended == 0 and "ID_FS_LABEL=BOOT\n" in said and "ID_FS_USAGE=filesystem\n" in said and took > 0.9


def test_it_looks_for_two_seconds(tmp_path):
    empty = tmp_path / "empty"
    empty.write_bytes(bytes(1 << 20))
    ended, said, took = ask(empty)
    assert (ended, said) == (1, "") and 1.9 < took < 2.5


def test_a_read_that_does_not_end_makes_that_no_longer(tmp_path):
    # The first one ends without an answer just before the time is over, and the next one does not end when it is asked to.
    slow, begun = tmp_path / "slow", tmp_path / "begun"
    slow.write_text(f"#!/bin/sh\n[ -e {begun} ] || {{ touch {begun}; sleep 1; exit 2; }}\ntrap '' TERM\nwhile :; do sleep 1; done\n")
    slow.chmod(0o755)
    ended, said, took = ask(tmp_path, slow)
    assert (ended, said) == (1, "") and took < 2.5
