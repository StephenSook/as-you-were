#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The large files of the rounds of this folder are packed, one raw.tar.xz for each round. No other file is, and none is left out.
raw.py check [<folder>]          are the archives those of raw.txt, and does each hold the files that raw.txt names, byte for byte?
raw.py unpack <folder> <new>     checks all of that and writes the whole folder as it was before it was packed
raw.py again [<folder>]          unpacks into a folder of its own for this time, asks both judges about each round there with the
                                 unchanged tests/rounds/again.py, and compares with again.txt. It needs Go
raw.py pack <folder>             packs, once. raw.txt gets a line for each file: SHA-256, length, name"""
import hashlib
import io
import lzma
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

NAMES = {"caller.jsonl", "guest.jsonl", "tcp.jsonl", "packets.pcap", "rows.jsonl", "second-ruler.txt", "deaf.jsonl", "traps.txt", "logs.txt"}
PACK, LIST = "raw.tar.xz", "raw.txt"


def line(data, name):
    return f"{hashlib.sha256(data).hexdigest()} {len(data)} {name}\n"


def pack(folder):
    if (folder / LIST).exists():
        sys.exit(f"{folder / LIST} is there: this folder is packed")
    lines = []
    for one in sorted(p for p in folder.iterdir() if p.is_dir()):
        files = sorted(p for p in one.rglob("*") if p.is_file() and p.name in NAMES)
        if not files:
            continue
        room = io.BytesIO()
        with tarfile.open(fileobj=room, mode="w", format=tarfile.USTAR_FORMAT) as tar:
            for path in files:
                data = path.read_bytes()
                info = tarfile.TarInfo(path.relative_to(one).as_posix())
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
                lines.append(line(data, path.relative_to(folder).as_posix()))
        data = lzma.compress(room.getvalue(), preset=9 | lzma.PRESET_EXTREME)
        (one / PACK).write_bytes(data)
        lines.append(line(data, f"{one.name}/{PACK}"))
    (folder / LIST).write_text("".join(lines), encoding="utf-8", newline="\n")
    held = dict(contents(folder))
    for name, data in held.items():
        if (folder / name).read_bytes() != data:
            sys.exit(f"{name} is not in its archive as it was. Nothing was taken away")
    for name in held:
        (folder / name).unlink()


def contents(folder):
    """Each packed file, name and bytes. It ends the program when an archive or a file is not the one that raw.txt names."""
    want = {}
    for row in (folder / LIST).read_text(encoding="utf-8").splitlines():
        digest, length, name = row.split(" ", 2)
        want[name] = (digest, int(length))
    packs = {p.relative_to(folder).as_posix() for p in folder.glob(f"*/{PACK}")}
    if packs != {n for n in want if n.endswith("/" + PACK)}:
        sys.exit("the archives in this folder are not those that raw.txt names")
    seen = set()

    def right(name, data):
        if want.get(name) != (hashlib.sha256(data).hexdigest(), len(data)) or name in seen:
            sys.exit(f"{name} is not the file that raw.txt names")
        seen.add(name)

    for name in sorted(packs):
        data = (folder / name).read_bytes()
        right(name, data)
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:xz") as tar:
            for member in tar:
                if not member.isreg():
                    sys.exit(f"{name} holds something that is no file")
                inner = f"{name.removesuffix(PACK)}{member.name}"
                one = tar.extractfile(member).read()
                right(inner, one)
                yield inner, one
    if seen != set(want):
        sys.exit(f"{min(set(want) - seen)} is in no archive")


def unpack(folder, new):
    held = dict(contents(folder))
    shutil.copytree(folder, new, ignore=shutil.ignore_patterns(PACK, LIST))
    for name, data in held.items():
        path = new / name
        if path.exists() or not path.resolve().is_relative_to(new.resolve()):
            sys.exit(f"{name} cannot be written there")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def main(words):
    here = Path(__file__).resolve().parent
    match words:
        case ["pack", folder]:
            pack(Path(folder))
        case ["check"] | ["check", _]:
            n = sum(1 for _ in contents(Path(words[1]) if words[1:] else here))
            print(f"{n} packed files are those that raw.txt names")
        case ["unpack", folder, new]:
            unpack(Path(folder), Path(new))
        case ["again"] | ["again", _]:
            folder = (Path(words[1]) if words[1:] else here).resolve()
            with tempfile.TemporaryDirectory() as room:
                name = f"results/{folder.name}"
                (Path(room) / "results").mkdir()
                unpack(folder, Path(room) / name)
                rounds = folder.parents[1] / "tests/rounds/again.py"
                return subprocess.run([sys.executable, rounds, name, "--check"], cwd=room).returncode
        case _:
            sys.exit(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
