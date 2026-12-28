#!/usr/bin/env python3
"""Nothing that belongs to a rented server or to the one who rents it gets into this repository.

usage: clean.py take <folder of raw files> <folder here>   copies its texts, with a word in the place of each address,
                                                           hardware address, id of a disk and name of the provider
       clean.py check [--private] <folder>...              ends with 1 and names each place that still has one.
                                                           With --private it refuses to run without $PRIVATE
       clean.py selftest                                   plants one of each and has to find it

$PRIVATE names a file with more words that may stand nowhere, one on each line, as <word> or <word><tab><what to write>.
It stays out of this repository.
"""
import contextlib
import io
import ipaddress
import os
import re
import sys
import tempfile
from pathlib import Path

LARGEST = 300_000  # bytes. A larger text is a table of the memory; the README of the round says what is left out.
SKIP = {".bin", ".tables", ".iomem", ".console"}
# With the port as tcpdump writes it: a.b.c.d.port. A version with four numbers is taken for an address too: the better mistake.
V4 = re.compile(r"(?<![\d.])((?:\d{1,3}\.){3}\d{1,3})(?:\.\d{1,5})?(?!\d)")
V6 = re.compile(r"(?<![\w:.])(?=[0-9a-fA-F:]*::|(?:[0-9a-fA-F]{1,4}:){7})[0-9a-fA-F]{1,4}(?::{1,2}[0-9a-fA-F]{1,4})+(?::{2})?(?![\w:])")
MAC = re.compile(r"(?<![\w:])(?:[0-9a-fA-F]{2}:){5}[0-9a-fA-F]{2}(?![\w:])")
LONG = re.compile(r"(?<![\w:])(?:[0-9a-fA-F]{2}:){7,}[0-9a-fA-F]{2}(?![\w:])")
UUID = re.compile(r"(?i)(?<=UUID=)[0-9a-f-]{8,36}|(?<=by-uuid/)[0-9a-f-]{8,36}|(?<=UUID : )[0-9a-f:]{20,}"
                  # The public key of this build of the kernel. A search for secrets takes it for one.
                  r"|(?<=kernel key: )[0-9a-f]{40}")
SERIAL = re.compile(r"(?i)(?<=serial number: )[A-Z0-9][\w.-]+|(?<=serial=)[A-Z0-9]{6,}|(?<=by-id/)[\w.-]+")
HOME = re.compile(r"(?i)(?:[A-Z]:)?[/\\](?:Users|home)[/\\](?!runner\b)[\w.-]+")


def outside(text):
    """Is this an address that somebody could reach, or one that holds a card's hardware address? Those for texts and
    those of an inner network are none."""
    try:
        at = ipaddress.ip_address(text)
    except ValueError:
        return False
    if at.version == 6 and at.packed[11:13] == b"\xff\xfe" and at.packed[8] & 2:  # Made from a hardware address, which has the bit the other way round.
        return True
    return at.is_global and (at.version == 4 or at.packed[0] >> 5 == 1)  # 2000::/3, the only ones given out


def words():
    path = os.environ.get("PRIVATE")
    if not path:
        return []
    rows = [line.split("\t") for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    if not rows:
        sys.exit(f"{path} names no word")
    return [(re.compile(re.escape(row[0]), re.I), row[1] if len(row) > 1 else "(left out)") for row in rows]


def places(text, more):
    """Each place with something in it that has to go: from, to, what to write."""
    for kind, what in ((V4, "(address)"), (V6, "(address)")):
        for m in kind.finditer(text):
            if outside(m[1] if kind is V4 else m[0]):
                yield m.start(), m.end(), what
    for m in MAC.finditer(text):
        if int(m[0][:2], 16) & 2 == 0 and set(m[0]) != set("0:"):  # One that a program made up has this bit.
            yield m.start(), m.end(), "(hardware address)"
    for m in LONG.finditer(text):  # As a firewall writes it: both ends and the kind of the packet.
        yield m.start(), m.end(), "(hardware address)"
    for kind, what in ((UUID, "(id)"), (SERIAL, "(id)"), (HOME, "(home)")):
        for m in kind.finditer(text):
            yield m.start(), m.end(), what
    for kind, what in more:
        for m in kind.finditer(text):
            yield m.start(), m.end(), what


def cleaned(text, more):
    """Places that overlap are one: the one that begins first and is longest names it, and all of them go."""
    out, at = [], 0
    for start, end, what in sorted(places(text, more), key=lambda place: (place[0], -place[1])):
        if start >= at:
            out += text[at:start], what
            at = end
        else:
            at = max(at, end)
    return "".join(out) + text[at:]


def take(source, target):
    more, left = words(), []
    if not more:
        sys.exit("PRIVATE has to name the words of these servers")
    for path in sorted(p for p in source.rglob("*") if p.is_file()):
        data, name = path.read_bytes(), cleaned(path.relative_to(source).as_posix(), more)
        if path.suffix == ".log":
            data = data.replace(b"\0", b"")  # What a crash left of a line that was not on the disk yet.
        if path.suffix in SKIP or b"\0" in data or len(data) > LARGEST:
            left.append(f"{name} {len(data)}")
        elif data:
            to = target / name
            to.parent.mkdir(parents=True, exist_ok=True)
            to.write_text(cleaned(data.decode("utf-8", "replace").replace("\r", ""), more), encoding="utf-8", newline="\n")
    (target / "left-out.txt").write_text("".join(row + "\n" for row in left) or "nothing\n", encoding="utf-8", newline="\n")


def check(folders, strict=False):
    more, bad, seen = words(), 0, 0
    if strict and not more:
        sys.exit("private words cannot be checked: PRIVATE is not set")
    for folder in folders:
        if not folder.exists():
            sys.exit(f"{cleaned(folder.as_posix(), more)} is not there")
        for path in sorted(p for p in ([folder] if folder.is_file() else folder.rglob("*")) if p.is_file()):
            seen += 1
            text, name = path.read_text(encoding="utf-8", errors="replace"), path.as_posix()
            in_name = list(places(path.relative_to(folder.parent).as_posix(), more)) or any(kind.search(name) for kind, _ in more)
            for start, _, what in [(0, 0, "its name")] * bool(in_name) + sorted(places(text, more)):
                bad += 1
                # The place, never the word itself, not even as a part of the name: this goes into public logs.
                print(f"{cleaned(name, more)}:{text.count(chr(10), 0, start) + 1}: {what}")
    if not seen:
        sys.exit("no file there")
    print(f"{seen} files read, {bad} places")
    if not more:
        print("private words were not checked: PRIVATE is not set")
    return 1 if bad else 0


def said(folder, strict=False):
    """What check gives back for this folder, and what it prints."""
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            code = check([folder], strict)
        except SystemExit as e:
            return "refused", str(e)
    return code, out.getvalue()


def selftest():
    # Put together here, so that this file itself holds none.
    planted = {"an address": "8.8." + "8.8", "an address with its port": "IP 8.8." + "8.8.443 >", "an address behind a letter": "v8.8." + "8.8",
               "a long address": "2606:4700" + "::1111", "an inner address made from a hardware address": "fe80::925a:8ff:" + "fe01:203", "a hardware address": "90:5a:08:" + "01:02:03",
               "what a firewall writes": ":".join(["00"] * 14), "a disk": "root=UUID=" + "0123abcd-" + "0000-1111-2222-333344445555",
               "a home": "/home/" + "somebody/x", "a serial number": "Serial Number: " + "S64ABC0123", "a word": "secret-host"}
    fine = "10.64.0.1 192.0.2.7 127.0.0.1 7.0.0-56 0000:01:00.0 02:ff:00:00:01:02 fe80::1 fe80::ff:fe00:102 a::b 2::3 12:34:56 1.2.3 10.64.0.1.443"
    with tempfile.TemporaryDirectory() as d:
        room = Path(d)
        # One word inside another, and two that overlap: nothing of either may stay.
        (room / "words").write_text("secret-host\tserver-a\nsecret\tserver-b\nalpha-beta\tserver-c\nbeta-gamma\tserver-d\n",
                                    encoding="utf-8")
        os.environ["PRIVATE"] = str(room / "words")
        more = words()
        failed = [f"{fine[a:b]} was taken for one" for a, b, _ in places(fine, more)]
        for text, want in (("a secret-host b", "a server-a b"), ("a alpha-beta-gamma b", "a server-c b")):
            if cleaned(text, more) != want:
                failed.append(f"a word in another one, or two that overlap, leave a part: {cleaned(text, more)!r}")
        failed += [f"{what} was not seen" for what, text in planted.items() if not list(places(text, more))]
        failed += [f"{what} is still there" for what, text in planted.items() if list(places(cleaned(text, more), more))]
        source, target = room / "from", room / "to"
        (source / "secret-host").mkdir(parents=True)
        (source / "secret-host/round").write_text("\n".join(planted.values()), encoding="utf-8")
        code, text = said(source)
        if code != 1 or "its name" not in text:
            failed.append("check let the planted ones pass")
        if "server-a/round" not in text or [what for what, word in planted.items() if word in text]:
            failed.append("check prints a private word")
        take(source, target)
        code, text = said(target, strict=True)
        if code != 0 or "were not checked" in text or not (target / "server-a/round").is_file():
            failed.append("take left something")
        del os.environ["PRIVATE"]
        code, text = said(target)
        if code != 0 or not text.splitlines()[-1].startswith("private words were not checked"):
            failed.append("without PRIVATE check does not say what it did not look for")
        if said(target, strict=True)[0] != "refused":
            failed.append("check --private runs without PRIVATE")
    print("\n".join(failed) or f"all {len(planted)} planted ones were found and taken out")
    return 1 if failed else 0


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["take", source, target]:
            take(Path(source), Path(target))
        case ["check", "--private", *folders] if folders:
            sys.exit(check([Path(f) for f in folders], strict=True))
        case ["check", *folders] if folders:
            sys.exit(check([Path(f) for f in folders]))
        case ["selftest"]:
            sys.exit(selftest())
        case _:
            sys.exit(__doc__)
