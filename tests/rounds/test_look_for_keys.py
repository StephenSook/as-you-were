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
