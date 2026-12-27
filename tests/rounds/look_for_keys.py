#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Is a part of one of these private keys in any file of a folder? It runs where the keys are, so that none of them has to be copied.

  python3 -I look_for_keys.py <folder> <key file>...

It only reads. It writes no file, starts no program, and says numbers alone: never a key, and never the name of a file with one.

What is packed (gzip, xz, bzip2, zip, tar, also one in the other or behind it) is opened in memory. What is in an archive and could not
be read, or lies behind its end, is told. An archive in the middle of a file of another kind is not looked for. A key is searched for by each of its lines that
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
import struct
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
    end = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as packed:
        for one in packed:
            yield one.name.encode(errors="surrogateescape")
            if one.isfile():
                yield packed.extractfile(one).read()
            elif one.type not in tarfile.SUPPORTED_TYPES:
                raise ValueError("a kind of file that nobody knows")
            end = one.offset_data + (0 if one.issym() or one.islnk() or one.isdir() or one.isdev() else -(-stored(one) // 512) * 512)
    yield from more(data[end:])  # tarfile ends at the first head that it cannot read, and does not say so.


def stored(one):
    """How many bytes a file has in the tar. One with holes has less there than it is long."""
    return sum(size for _, size in one.sparse) if one.sparse is not None else one.size


def unzip(data):
    with zipfile.ZipFile(io.BytesIO(data)) as packed:
        at = 0
        for one in sorted(packed.infolist(), key=lambda one: one.header_offset):  # Two of them can have one name.
            yield one.filename.encode()
            yield packed.read(one)
            if one.header_offset != at:
                raise ValueError("something lies between the files")
            name, extra = struct.unpack_from("<HH", data, at + 26)
            at += 30 + name + extra + one.compress_size
            if one.flag_bits & 8:  # Its sum and its sizes come behind it, in one of four forms.
                at = next((at + size for size in (12, 16, 20, 24) if data[at + size:at + size + 4] in (b"PK\3\4", b"PK\1\2")), -1)
        if packed.start_dir != at:
            raise ValueError("something lies between the files")
        end = data.rindex(b"PK\5\6") + 22 + len(packed.comment)
    yield from more(data[end:])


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
    if data.startswith(b"PK\3\4"):
        return "zip", unzip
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
        except (OSError, ValueError, EOFError, RuntimeError, NotImplementedError, struct.error, lzma.LZMAError, zlib.error, tarfile.TarError,
                zipfile.BadZipFile):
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
