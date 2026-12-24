#!/usr/bin/env python3
"""alive.py <folder of a server>: does its QEMU run? 0 yes, with its process on stdout. 3 no. Anything else: that cannot be
said, and then nothing of the server may be stopped or deleted.

QEMU was told to write its number into qemu.pid of that folder. It keeps that file open until it ends. So it is known by its
words together with that open file: a number alone, or the words alone, can belong to another program.
"""
import os
import pathlib
import sys
import time


class Unsure(Exception):
    pass


def told(file):
    """The processes of this user that were told to write that file."""
    found, words = [], [b"-pidfile", os.fsencode(file)]
    for at in pathlib.Path("/proc").glob("[0-9]*"):
        try:
            said = (at / "cmdline").read_bytes().split(b"\0")
            if words in (said[i:i + 2] for i in range(len(said))):
                found.append(int(at.name))
        except (FileNotFoundError, ProcessLookupError):
            continue  # it has just ended
        except PermissionError:
            if at.stat().st_uid == os.getuid():
                raise
    return found


def has_open(process, file):
    """Whether that process has the file open, also when the file has no name any more: QEMU takes it away before it ends."""
    names = [os.path.realpath(file), os.path.realpath(file) + " (deleted)"]
    for number in os.listdir(f"/proc/{process}/fd"):
        try:
            if os.readlink(f"/proc/{process}/fd/{number}") in names:
                return True
        except FileNotFoundError:
            continue  # closed meanwhile
    return False


def look(folder, patience=3.0):
    """The process, or None if there is none. At its start and at its end QEMU has the words, but not the file, for a moment."""
    file, end = pathlib.Path(folder) / "qemu.pid", time.monotonic() + patience
    while True:
        why, runs = "", []
        for process in told(file):
            try:
                if has_open(process, file):
                    runs.append(process)
                else:
                    why = f"process {process} was started with {file}, and does not have it open"
            except (FileNotFoundError, ProcessLookupError):
                continue
            except PermissionError:  # so says Linux of one that is just ending, too
                why = f"what process {process} has open cannot be seen"
        if len(runs) > 1:
            raise Unsure(f"more than one process has {file} open: {runs}")
        if runs or not why:
            return runs[0] if runs else None
        if time.monotonic() > end:
            raise Unsure(why)
        time.sleep(0.05)


if __name__ == "__main__":
    try:
        process = look(sys.argv[1])
    except (Unsure, OSError) as error:
        sys.exit(f"{type(error).__name__}: {error}")
    if process is None:
        sys.exit(3)
    print(process)
