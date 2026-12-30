#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Is a part of one of these private keys in any file of a folder? It runs where the keys are, so that none of them has to be copied.

  python3 -I look_for_keys.py [--names] <folder> <key file>...

It only reads. It writes no file, starts no program, and says numbers alone: never a key, and the names of files with one only with
--names. tests/ci/keys.sh asks it for all programs that play rounds.

It is there for a key that came into the files by accident: our own programs wrote them, and a log or a dump can hold more than it
should. It is not made for an archive that somebody built to hide something from it.

What is packed with gzip, xz, bzip2 or tar, also one in the other, is opened in memory. The whole of each unpacked stream is searched as
it is, so a line in a tar is found whatever the heads of the tar say, and then each of its files is opened. What could not be opened is
counted and told. So is every zip: no folder of our results has one.

A key is searched for by each of its lines that belong to it alone: not by the marks, not by short ends, and not by the line that every
key of OpenSSH begins with. A line of hex digits is also searched for in capitals, as the bytes that it means, and as base64 of them.
Before it looks, it plants all of these in a text, as it is and packed in four ways, and has to find each of them in each of the five.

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
import stat
import sys
import tarfile
import zlib

LEAST = 20  # signs. A shorter line could be in any file.
OPENSSH = b"b3BlbnNzaC1rZXktdjEA"  # Every key of OpenSSH begins with this line.
XZ, DEEP = b"\xfd7zXZ\0", 8
# How files begin that it does not open: zip, zstd, 7z, lz4, squashfs, qcow2, the older form of xz, compress, rar and lzop.
CLOSED = (b"PK\3\4", b"\x28\xb5\x2f\xfd", b"7z\xbc\xaf", b"\x04\x22\x4d\x18", b"hsqs", b"QFI\xfb", b"]\0\0", b"\x1f\x9d", b"Rar!", b"\x89LZO")


def wanted(path):
    """What of this key is searched for."""
    data = path.read_bytes()
    found = {data} if len(data) >= LEAST and (b"\0" in data or not data.isascii()) else set()  # Not a text: then all of it, too.
    for line in data.replace(b"\r", b"").split(b"\n"):
        if len(line) < LEAST or line.startswith((b"-----", OPENSSH)):
            continue
        found.add(line)
        if re.fullmatch(rb"(?:[0-9a-fA-F]{2}){16,}", line):
            means = bytes.fromhex(line.decode())
            found |= {line.upper(), line.lower(), means, base64.b64encode(means).rstrip(b"=")}
    return found


def more(data):
    """What lies behind the end of an archive. Zeros fill it up. Another archive can follow, and is opened. All else is told."""
    if data := data.lstrip(b"\0"):
        if not inside(data):
            raise ValueError("something else lies behind the end")
        yield data


def stream(new):
    """Of gzip, xz and bzip2: one part after the other, and a line can begin in one and end in the next."""
    def opens(data):
        begins, out = data[:3], []
        try:
            while data.startswith(begins):
                one = new()
                out.append(one.decompress(data))
                if not one.eof:
                    raise ValueError("it is cut off")
                data = one.unused_data.lstrip(b"\0")
        finally:
            yield b"".join(out)
        yield from more(data)
    return opens


def untar(data):
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as packed:
        for one in packed:
            if one.isfile():
                yield packed.extractfile(one).read()
            elif one.type not in tarfile.SUPPORTED_TYPES:
                raise ValueError("a kind of file that nobody knows")
        yield from more(data[packed.offset:])  # It ends at the first head that it cannot read, and does not say so.


def is_tar(data):
    """An old one does not have the word ustar, but the sum of its first head is right."""
    try:
        return bool(tarfile.TarInfo.frombuf(data[:512], "utf-8", "surrogateescape"))
    except tarfile.HeaderError:
        return data[257:262] == b"ustar"


def inside(data):
    """The kind of this archive and what opens it, or nothing."""
    for begins, kind, new in ((b"\x1f\x8b\x08", "gzip", lambda: zlib.decompressobj(31)), (XZ, "xz", lzma.LZMADecompressor),
                              (b"BZh", "bzip2", bz2.BZ2Decompressor)):
        if data.startswith(begins):
            return kind, stream(new)
    return ("tar", untar) if is_tar(data) else None


def hits(data, lines, seen, deep=0):
    """How many of the lines are in these bytes, or in what is packed in them."""
    seen["bytes"] += len(data)
    found = {line for line in lines if line in data}
    if packed := inside(data):
        kind, opens = packed
        seen[kind] += 1
        try:
            if deep == DEEP:
                raise ValueError("too deep")
            for part in opens(data):
                found |= hits(part, lines, seen, deep + 1)
        except Exception:  # Whatever stopped it, the rest was not read.
            seen["not opened"] += 1
    seen["not opened"] += data.startswith(CLOSED)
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
    ways = (lambda data: data, gzip.compress, lzma.compress, tar, lambda data: gzip.compress(tar(data)))
    text = b"a line\n" + b"".join(b"sshd: " + line + b" end\n" for line in lines)
    found = sum(len(hits(way(text), lines, Counter())) for way in ways)
    if any(hits(way(b"a line\nsshd: nothing end\n"), lines, Counter()) for way in ways):
        return len(lines) * len(ways), -1
    return len(lines) * len(ways), found


def main(folder, *keys, names=False):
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
    for place, folders, others in os.walk(folder, onerror=strange.append):
        for name in sorted(folders + others):
            path = Path(place) / name
            its = in_name = hits(os.fsencode(path.relative_to(folder)), lines, Counter())
            if path.is_symlink():
                its = its | hits(os.fsencode(os.readlink(path)), lines, seen)
                seen["links"] += 1
            elif path.is_file():
                files += 1
                its = its | hits(path.read_bytes(), lines, seen)
            elif stat.S_IFMT(path.stat().st_mode) not in (stat.S_IFDIR, stat.S_IFSOCK, stat.S_IFIFO):  # These three hold nothing.
                strange.append(name)
            found |= its
            holding += bool(its)
            if its and names:
                print("  in", "a file whose name holds a key" if in_name else path.relative_to(folder).as_posix())
    archives = ", ".join(f"{kind} {seen[kind]}" for kind in ("tar", "xz", "gzip", "bzip2") if seen[kind]) or "none"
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


def program():
    words = sys.argv[1:]
    if names := words[:1] == ["--names"]:
        del words[0]
    if len(words) < 2:
        print(__doc__)
        raise SystemExit(2)
    try:
        code = main(*words, names=names)
    except Exception as error:  # Python would end with 1 then, and that says that a key was found.
        print(f"NOT SEARCHED: {type(error).__name__}")
        code = 2
    raise SystemExit(code)


if __name__ == "__main__":
    program()
