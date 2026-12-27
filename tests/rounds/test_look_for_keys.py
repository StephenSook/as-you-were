# SPDX-License-Identifier: Apache-2.0
"""The search that runs where the keys are. Every key here was made for the test."""
import base64
import bz2
import gzip
import io
import lzma
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tarfile
import zipfile

import pytest

import look_for_keys as look

PROGRAM = Path(look.__file__)


@pytest.fixture(scope="module")
def keys(tmp_path_factory):
    """Such as a server has: three of ssh, one of a certificate, and three lines of virtax's."""
    place, made = tmp_path_factory.mktemp("keys"), []
    for name, kind in ("ed25519", "ed25519"), ("rsa", "rsa"), ("ecdsa", "ecdsa"), ("ca-key.pem", "ecdsa"):
        form = ["-m", "PKCS8"] if name == "ca-key.pem" else []
        subprocess.run(["ssh-keygen", "-q", "-t", kind, *form, "-N", "", "-C", "made here", "-f", place / name], check=True, stdin=subprocess.DEVNULL)
        made.append(place / name)
    for name, text in ("api-key", f"vx_{secrets.token_urlsafe(32)}\n"), ("kek", secrets.token_hex(32) + "\n"), ("node-key", secrets.token_hex(32)):
        (place / name).write_text(text)
        made.append(place / name)
    return made


@pytest.fixture
def folder(tmp_path):
    (tmp_path / "run/deep").mkdir(parents=True)
    (tmp_path / "run/console.txt").write_text("a line\n")
    (tmp_path / "run/deep/raw.tar.xz").write_bytes(tar(b"nothing\n", "w:xz"))
    return tmp_path / "run"


def tar(data, mode="w"):
    file = io.BytesIO()
    with tarfile.open(fileobj=file, mode=mode) as packed:
        one = tarfile.TarInfo("judged/log.txt")
        one.size = len(data)
        packed.addfile(one, io.BytesIO(data))
    return file.getvalue()


def zipped(data):
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as packed:
        packed.writestr("log.txt", data)
    return file.getvalue()


WAYS = {"as it is": lambda data: data, "gzip": gzip.compress, "xz": lzma.compress, "bzip2": bz2.compress, "tar": tar, "zip": zipped,
        "tar.xz": lambda data: tar(data, "w:xz"), "a tar.xz in a tar": lambda data: tar(tar(data, "w:xz"))}


def one_line(key):
    return next(line for line in key.read_bytes().splitlines()[::-1] if not line.startswith(b"---") and len(line) >= look.LEAST)


def test_a_folder_without_a_key(keys, folder, capsys):
    assert look.main(folder, *keys) == 0
    said = capsys.readouterr().out
    assert "key files: 7, of them without a line to search for: 0" in said and "files: 2, links: 0, archives opened: tar 1, xz 1" in said
    many, found = (int(word.strip(",\n")) for word in said.split("planted: ")[1].split("\n")[0].split(", found: "))
    assert many == found > 5 * len(keys) and "HITS: 0 lines, in 0 files" in said


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("which", range(7))
def test_one_line_of_any_key_is_found(keys, folder, capsys, way, which):
    (folder / "deep/one.bin").write_bytes(WAYS[way](b"sshd: " + one_line(keys[which]) + b" end\n"))
    assert look.main(folder, *keys) == 1
    said = capsys.readouterr().out
    assert "in 1 files" in said and "HITS: 0" not in said and "one.bin" not in said


@pytest.mark.parametrize("form", ["capitals", "bytes", "base64", "a file's name", "a link"])
def test_other_forms_of_a_key_are_found(keys, folder, form):
    line = one_line(next(key for key in keys if key.name == "kek"))
    means = bytes.fromhex(line.decode())
    if form == "a file's name":
        (folder / line.decode()).write_text("")
    elif form == "a link":
        os.symlink(line.decode(), folder / "link")
    else:
        (folder / "some.bin").write_bytes({"capitals": line.upper(), "bytes": b"\1" + means, "base64": base64.b64encode(means)}[form])
    assert look.main(folder, *keys) == 1


def leak(folder, made, line):
    """A file with this line in an archive, and not to be seen without opening it: some of them store a short text as it is."""
    data = made(b"sshd: " + line + b" end\n" + b"and much more\n" * 99)
    assert line not in data
    (folder / "deep/one.bin").write_bytes(data)


def two_of_one_name(data):
    """A reader that asks by name gets the last one twice."""
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as packed, pytest.warns(UserWarning, match="Duplicate name"):
        packed.writestr("log.txt", data)
        packed.writestr("log.txt", "nothing\n")
    return file.getvalue()


def old_tar(data):
    """As before 1988, without the word ustar."""
    head = bytearray(tar(gzip.compress(data)))
    head[257:265] = bytes(8)
    head[148:156] = b" " * 8
    head[148:156] = b"%06o\0 " % sum(head[:512])
    return bytes(head)


def in_two_parts(data):
    middle = len(data) // 2
    return gzip.compress(data[:middle]) + gzip.compress(data[middle:])


@pytest.mark.parametrize("made", [
    two_of_one_name, old_tar, in_two_parts,
    lambda data: tar(b"nothing\n") + tar(gzip.compress(data)),
    lambda data: tar(b"nothing\n") + tar(b"nothing\n") + tar(gzip.compress(data)),
    lambda data: tar(b"nothing\n") + gzip.compress(data),
    lambda data: lzma.compress(b"nothing\n") + gzip.compress(data),
    lambda data: bz2.compress(b"nothing\n") + lzma.compress(data),
    lambda data: gzip.compress(b"nothing\n") + bytes(512) + bz2.compress(data),
    lambda data: zipped(b"nothing\n") + gzip.compress(data)],
    ids=["two files of one name in a zip", "a tar without ustar", "a line in two parts of a gzip", "a second tar after the first", "a third tar",
         "a gzip after a tar", "a gzip after an xz", "an xz after a bzip2", "a bzip2 after a gzip", "a gzip after a zip"])
def test_what_comes_later_in_an_archive_is_searched_too(keys, folder, capsys, made):
    leak(folder, made, one_line(keys[0]))
    assert look.main(folder, *keys) == 1, capsys.readouterr().out


def broken_header(data):
    """The second file of a tar has a head with a wrong sum. tarfile ends there and says nothing."""
    whole = bytearray(tar(b"nothing\n")[:1024] + tar(gzip.compress(data)))
    whole[1024] ^= 1
    return bytes(whole)


def strange_kind(data):
    file = io.BytesIO()
    with tarfile.open(fileobj=file, mode="w") as packed:
        one, inner = tarfile.TarInfo("a"), gzip.compress(data)
        one.type, one.size = b"Z", len(inner)
        packed.addfile(one)
        file.write(inner.ljust(512 * -(-len(inner) // 512), b"\0"))
    return file.getvalue()


def not_in_the_list(data):
    """A zip whose list at the end does not name its first file."""
    file = io.BytesIO()
    with zipfile.ZipFile(file, "w", zipfile.ZIP_DEFLATED) as packed:
        packed.writestr("log.txt", data)
        packed.writestr("other.txt", "nothing\n")
        del packed.filelist[0]
    return file.getvalue()


@pytest.mark.parametrize("made", [
    broken_header, strange_kind, not_in_the_list,
    lambda data: tar(b"nothing\n") + b"\1" + tar(gzip.compress(data)),
    lambda data: tar(gzip.compress(data))[:560],
    lambda data: lzma.compress(b"nothing\n") + b"\1" + gzip.compress(data),
    lambda data: bz2.compress(b"nothing\n") + b"\1" + gzip.compress(data),
    lambda data: gzip.compress(b"nothing\n") + b"\1" + gzip.compress(data),
    lambda data: zipped(b"nothing\n") + b"\1" + gzip.compress(data)],
    ids=["a broken second head in a tar", "a kind of file in a tar that nobody knows", "a file that the list of a zip leaves out", "a tar at an odd place",
         "a tar that ends early", "something after an xz", "something after a bzip2", "something after a gzip", "something after a zip"])
def test_what_cannot_be_read_to_its_end_is_told(keys, folder, capsys, made):
    """The key is packed in the part that is not read, so nobody could say that it is not there."""
    leak(folder, made, one_line(keys[0]))
    assert look.main(folder, *keys) == 2
    said = capsys.readouterr().out
    assert "not opened or not read to the end: 1\n" in said and "NOT SEARCHED IN FULL" in said


@pytest.mark.parametrize("form", ["gnu", "pax", "ustar", "v7", "a zip that was written into a pipe", "a zip of the program zip"])
def test_an_ordinary_archive_is_read_to_its_end(keys, folder, tmp_path, capsys, form):
    """With folders, links, a file with holes, an empty one and a long name in it. The key lies in the last file."""
    place = tmp_path / "place"
    (place / "in").mkdir(parents=True)
    with (place / "in/holes").open("wb") as file:
        for at in 1 << 16, 1 << 20:
            file.seek(at)
            file.write(b"some\n")
        file.truncate(1 << 21)
    (place / "in/empty").write_text("")
    os.symlink("empty", place / "in/link")
    os.link(place / "in/empty", place / "in/other")
    (place / ("in/" + "long" * 20)).write_text("a line\n")
    for text, code in ("nothing", 0), (one_line(keys[0]).decode(), 1):
        (place / "z.gz").write_bytes(gzip.compress(text.encode() + b"\nand much more\n" * 99))
        path = folder / "one.bin"
        path.unlink(missing_ok=True)
        if "pipe" in form:
            class Pipe(io.RawIOBase):
                """Nobody can go back in it, so the sums and the sizes come behind each file."""
                writable, seekable = lambda self: True, lambda self: False
                write = lambda self, data: out.write(data)
            with path.open("wb") as out, zipfile.ZipFile(Pipe(), "w", zipfile.ZIP_DEFLATED) as packed:
                for one in sorted(place.rglob("*")):
                    packed.write(one, one.relative_to(place))
        elif "zip" in form:
            subprocess.run(["zip", "-qry", path.with_suffix(".zip"), "in", "z.gz"], cwd=place, check=True)
            path.with_suffix(".zip").rename(path)
        else:
            subprocess.run(["tar", f"--format={form}", *(["-S"] if form in ("gnu", "pax") else []), "-cf", path, "in", "z.gz"], cwd=place, check=True)
        assert look.main(folder, *keys) == code
        assert "not opened or not read to the end: 0\n" in capsys.readouterr().out


def test_it_never_says_a_key_or_writes_a_file(keys, folder):
    (folder / "leak.txt").write_bytes(b"\n".join(map(one_line, keys)))
    before = {path: path.stat().st_mtime_ns for path in [*folder.rglob("*"), *keys, folder, keys[0].parent]}
    done = subprocess.run([sys.executable, "-I", PROGRAM, folder, *keys], capture_output=True, text=True)
    assert done.returncode == 1 and not done.stderr and "leak" not in done.stdout and "HITS: 7 lines, in 1 files" in done.stdout
    assert not any(line.decode() in done.stdout for key in keys for line in look.wanted(key) if line.isascii())
    assert before == {path: path.stat().st_mtime_ns for path in [*folder.rglob("*"), *keys, folder, keys[0].parent]}


@pytest.mark.parametrize("what", ["a key file that is not there", "an empty key file", "only the first line of a key", "no folder", "an empty folder",
                                  "a broken archive", "a kind of archive that it cannot open"])
def test_what_was_not_searched_is_no_good_end(keys, folder, tmp_path, what):
    odd = tmp_path / "odd"
    if what == "an empty key file":
        odd.write_text("")
    elif what == "only the first line of a key":
        odd.write_bytes(look.OPENSSH + b"\n")
    elif what == "an empty folder":
        folder = tmp_path / "empty"
        folder.mkdir()
    elif what == "no folder":
        folder = tmp_path / "nowhere"
    elif what == "a broken archive":
        (folder / "cut.tar.xz").write_bytes((folder / "deep/raw.tar.xz").read_bytes()[:-40])
    elif what == "a kind of archive that it cannot open":
        (folder / "a.zst").write_bytes(b"\x28\xb5\x2f\xfd and more")
    more = [odd] if "key" in what and "archive" not in what else []
    done = subprocess.run([sys.executable, "-I", PROGRAM, folder, *keys, *more], capture_output=True, text=True)
    assert done.returncode == 2 and "NOT SEARCHED" in done.stdout and not done.stderr, done.stdout + done.stderr


def test_a_search_that_does_not_find_its_plants_says_so(keys, folder, monkeypatch, capsys):
    monkeypatch.setattr(look, "inside", lambda data: None)
    assert look.main(folder, *keys) == 2 and "NOT SEARCHED: the search does not find what was planted" in capsys.readouterr().out
