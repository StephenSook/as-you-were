"""What the disk itself holds, block by block, when no machine writes to it any more.

  disks_look.py read <block>        in a machine that has the disk as a block of this name: all of it that is not zero, to the
                                    standard output. A path with a slash in it is a file or a device
  disks_look.py look <folder>       on the server: puts that together again as a file in this folder, lets e2fsprogs check the
                                    file system in it and take out the files of disks_guest.py, and writes down what they are

`look` repairs nothing. The journal alone is carried out first, as every mount does it."""
import errno
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys

PART = 1 << 20
HEAD = struct.Struct("<QI")  # Where it lies, and how many bytes follow. None: that is the end of the disk.
TAG = re.compile(rb"([0-9a-f]{32}) ([a-z]+) (\d+) (\d+) (?=[0-9a-f])")


def device(block):
    if "/" in block:
        return block
    found = [name for name in os.listdir("/sys/block") if serial(name) == block]
    if len(found) != 1:
        raise SystemExit(f"{len(found)} blocks here have the name {block}")
    return "/dev/" + found[0]


def serial(name):
    try:
        return Path("/sys/block", name, "serial").read_text().strip()
    except OSError:
        return None


def read(block, out):
    at = 0
    with open(device(block), "rb", buffering=0) as disk:
        while part := disk.read(PART):
            if part.count(0) != len(part):
                out.write(HEAD.pack(at, len(part)) + part)
            at += len(part)
    out.write(HEAD.pack(at, 0))
    out.flush()


def put_together(stream, path):
    def exactly(size):
        data = stream.read(size)
        if len(data) != size:
            raise SystemExit("the disk was not read to its end")
        return data

    with path.open("xb") as f:
        while True:
            at, size = HEAD.unpack(exactly(HEAD.size))
            if not size:
                f.truncate(at)
                return
            f.seek(at)
            f.write(exactly(size))


def told(folder, *command):
    done = subprocess.run(command, cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace")
    return dict(code=done.returncode, says=(done.stdout + done.stderr)[-4000:])


def tags(path):
    """Whose lines begin anywhere on this disk, also outside of every file. A line begins with a sector."""
    found, at = {}, 0
    with path.open("rb", buffering=0) as f:
        while (at := next_data(f, at)) is not None:
            f.seek(at)
            part = f.read(PART)
            for start in range(0, len(part), 512):
                if tag := TAG.match(part, start):
                    name = f"{tag[1].decode()} {tag[2].decode()}"
                    found[name] = found.get(name, 0) + 1
            at += len(part)
    return found


def next_data(f, at):
    """Where something is written again. The disks are mostly empty. Each part begins with a whole one, as it was read."""
    try:
        return os.lseek(f.fileno(), at, os.SEEK_DATA) // PART * PART
    except OSError as e:
        if e.errno != errno.ENXIO:
            raise
        return None


def look(stream, folder):
    folder.mkdir()
    image = folder / "disk"
    put_together(stream, image)
    said = dict(bytes=image.stat().st_size, journal=told(folder, "e2fsck", "-y", "-E", "journal_only", "disk"),
                file_system=told(folder, "e2fsck", "-f", "-n", "disk"), files={}, tags=tags(image))
    said["names"] = told(folder, "debugfs", "-R", "ls -p /", "disk")["says"]
    for name in sorted(set(re.findall(r"/(lines-[a-z]+-\d+)/", said["names"]))):
        told(folder, "debugfs", "-R", f"dump /{name} {name}", "disk")
        with (folder / name).open("rb") as f:
            said["files"][name] = dict(size=os.fstat(f.fileno()).st_size, sha256=file_digest(f, "sha256").hexdigest())
    return said


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in ("read", "look"):
        raise SystemExit(__doc__)
    if sys.argv[1] == "read":
        read(sys.argv[2], sys.stdout.buffer)
    else:
        print(json.dumps(look(sys.stdin.buffer, Path(sys.argv[2]))))


if __name__ == "__main__":
    main()
