#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Is a part of one of these private keys in any file of a folder? It runs where the keys are, so that none of them has to be copied.

  python3 -I look_for_keys.py <folder> <key file>...

It only reads. It writes no file, starts no program, and says numbers alone: never a key, and never the name of a file with one.

What is packed (gzip, xz, bzip2, zip, tar, also one in the other) is opened in memory. A key is searched for by each of its lines that
belong to it alone, as tests/ci/keys.sh does. A line of hex digits is also searched for in capitals, as the bytes that it means, and as
base64 of them. Before it looks, it plants each of these in a text of its own, as it is and packed in four ways, and has to find them all.

Exit code: 0 nothing found, 1 a key is in there, 2 the search could not be done, or something could not be opened."""
import base64
import bz2
from collections import Counter
import gzip
import io
import lzma
import os
from pathlib import Path
import re
import sys
import tarfile
import zipfile
import zlib

LEAST = 20  # signs. A shorter line could be in any file.
OPENSSH = b"b3BlbnNzaC1rZXktdjEA"  # Every key of OpenSSH begins with this line.
XZ, DEEP = b"\xfd7zXZ\0", 8
CLOSED = {b"\x28\xb5\x2f\xfd": "zstd", b"7z\xbc\xaf": "7z", b"\x04\x22\x4d\x18": "lz4", b"hsqs": "squashfs", b"QFI\xfb": "qcow2"}


def wanted(path):
    """What of this key is searched for."""
    data, found = path.read_bytes(), set()
    if b"\0" in data or not data.isascii():  # Not a text: then all of it.
        return {data} if len(data) >= LEAST else set()
    for line in data.replace(b"\r", b"").split(b"\n"):
        if len(line) < LEAST or line.startswith((b"-----", OPENSSH)):
            continue
        found.add(line)
        if re.fullmatch(rb"(?:[0-9a-fA-F]{2}){16,}", line):
            means = bytes.fromhex(line.decode())
            found |= {line.upper(), line.lower(), means, base64.b64encode(means).rstrip(b"=")}
    return found


def unzip(data):
    with zipfile.ZipFile(io.BytesIO(data)) as packed:
        for name in packed.namelist():
            yield name.encode()
            yield packed.read(name)


def untar(data):
    with tarfile.open(fileobj=io.BytesIO(data)) as packed:
        for one in packed:
            yield one.name.encode()
            if one.isfile():
                yield packed.extractfile(one).read()


def inside(data):
    """The kind of this archive and what is in it, or nothing."""
    for begins, kind, opens in ((b"\x1f\x8b\x08", "gzip", gzip.decompress), (XZ, "xz", lzma.decompress), (b"BZh", "bzip2", bz2.decompress)):
        if data.startswith(begins):
            return kind, lambda: [opens(data)]
    if data[257:262] == b"ustar":
        return "tar", lambda: untar(data)
    if data.startswith(b"PK\3\4"):
        return "zip", lambda: unzip(data)
    return None


def hits(data, lines, seen, deep=0):
    """How many of the lines are in these bytes, or in what is packed in them."""
    seen["bytes"] += len(data)
    found = {line for line in lines if line in data}
    if packed := inside(data):
        kind, opens = packed
        seen[kind] += 1
        try:
            if deep == DEEP:
                raise ValueError
            for part in opens():
                found |= hits(part, lines, seen, deep + 1)
        except (OSError, ValueError, EOFError, RuntimeError, lzma.LZMAError, zlib.error, tarfile.TarError, zipfile.BadZipFile):
            seen["not opened"] += 1
    seen["not opened"] += any(data.startswith(begins) for begins in CLOSED)
    return found


def planted(lines):
    """How many plants there were and how many of them the search found. A text without one has to have none."""
    def tar(data):
        file = io.BytesIO()
        with tarfile.open(fileobj=file, mode="w:xz") as packed:
            one = tarfile.TarInfo("a/log.txt")
            one.size = len(data)
            packed.addfile(one, io.BytesIO(data))
        return file.getvalue()
    ways, found = (lambda data: data, gzip.compress, lzma.compress, tar, lambda data: gzip.compress(tar(data))), 0
    for line in lines:
        text = b"a line\nsshd: " + line + b" end\n"
        found += sum(line in hits(way(text), lines, Counter()) for way in ways)
    if any(hits(way(b"a line\nsshd: nothing end\n"), lines, Counter()) for way in ways):
        return len(lines) * len(ways), -1
    return len(lines) * len(ways), found


def main(folder, *keys):
    folder, seen, found, files, holding, strange = Path(folder), Counter(), set(), 0, 0, []
    each = [wanted(Path(key)) for key in keys]
    lines = set().union(*each)
    print(f"key files: {len(keys)}, of them without a line to search for: {sum(not one for one in each)}. Lines to search for: {len(lines)}")
    if not keys or not all(each):
        print("NOT SEARCHED: each key file has to have a line that is its own")
        return 2
    many, good = planted(lines)
    print(f"planted: {many}, found: {good}")
    if good != many:
        print("NOT SEARCHED: the search does not find what was planted, or finds what was not")
        return 2
    for place, folders, names in os.walk(folder, onerror=strange.append):
        for name in folders + names:
            path = Path(place) / name
            its = hits(os.fsencode(path.relative_to(folder)), lines, Counter())  # The name of a file can hold one too.
            if path.is_symlink():
                its |= hits(os.fsencode(os.readlink(path)), lines, seen)
                seen["links"] += 1
            elif path.is_file():
                files += 1
                its |= hits(path.read_bytes(), lines, seen)
            elif not path.is_dir():
                strange.append(name)
            found |= its
            holding += bool(its)
    archives = ", ".join(f"{kind} {seen[kind]}" for kind in ("tar", "xz", "gzip", "bzip2", "zip") if seen[kind]) or "none"
    print(f"files: {files:,}, links: {seen['links']}, archives opened: {archives}. Searched: {seen['bytes']:,} bytes, with what was packed")
    print(f"not opened or not read to the end: {seen['not opened'] + len(strange)}")
    print(f"HITS: {len(found)} lines, in {holding} files")
    if found:
        return 1
    if not files or seen["not opened"] or strange:
        print("NOT SEARCHED IN FULL")
        return 2
    print("no line of these keys is in this folder")
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    try:
        raise SystemExit(main(*sys.argv[1:]))
    except OSError as error:
        print(f"NOT SEARCHED: {type(error).__name__}: {error.strerror}")
        raise SystemExit(2) from None
