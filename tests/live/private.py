#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The words that may stand nowhere, as their SHA-256 hashes, so that the words themselves never lie on a rented server.

  private.py make <list> <hashes>    on my own computer: writes the hashes of a list as tests/metal/clean.py reads it, one <word> or
                                     <word><tab><what to write> on each line. Neither file may lie in this repository
  private.py own <file>              prints the line for $OWN_NAME: the hash of the one name in this file, that of the server that crashes. It says its
                                     own name in the prompt for a login, and only there it is no reason to stop (console.py)

A hash is no lock: short words and addresses can be found back from theirs. So the file with them always has the name NAME, which .gitignore leaves
out and a test looks for, and on the server only its owner can read it (mode 600). With other rights it is not taken.

$PRIVATE_HASHES names that file. Each line is <length> <hash> of one word or phrase in small letters, with one space where the list has any room.

A text is brought into the same form, and then each stretch of it that is as long as one of the words is hashed. So a word is found wherever it
stands, also inside a longer one. Escape sequences of a terminal and control characters are taken out before, so that they split no word
(`forms`). The length makes a hash still easier to guess, and it is the price for that.

Without the file, or with one that is empty, has a line of another form or can be read by others, nothing is called clean: `found` raises NoList."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
NAME = "private-hashes.txt"
LINE = re.compile(r"([1-9]\d{0,3}) ([0-9a-f]{64})")
# What a terminal does not show: a title or another string with its end, a colour or a move, and the short ones.
ESCAPE = re.compile(r"\x1b[\]PX^_].*?(?:\x07|\x9c|\x1b\\)|(?:\x1b\[|\x9b)[0-?]*[ -/]*[@-~]|\x1b[ -/]*[0-~]", re.S)
# The console has numbers to the base 16 and to the base 10 that change with each crash. A shorter word can be in one of them by chance.
SHORT, SHORT_NUMBER, NUMBER = 4, 6, re.compile(r"[0-9a-f]+")


class NoList(Exception):
    """Nobody can say whether a private word is in it."""


def hashes():
    """The hashes by the length of their words."""
    path, lines = os.environ.get("PRIVATE_HASHES"), []
    try:
        if path and (os.name != "posix" or not Path(path).stat().st_mode & 0o077):
            lines = Path(path).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        pass
    rows = [LINE.fullmatch(line) for line in lines]
    if not rows or not all(rows):
        raise NoList("PRIVATE_HASHES has to name the file with the hashes of the private words, and only its owner may read it (mode 600)")
    its = {}
    for row in rows:
        its.setdefault(int(row[1]), set()).add(row[2])
    return its


def plain(text):
    """Small letters, one space for any room, and none of the characters that show nothing."""
    return " ".join("".join(one for one in text.lower() if one.isprintable() or one.isspace()).split())


def forms(text):
    """The text in each form in which a word could be read. A line that goes on in the next one is a room in one form and nothing in the other. In
    the last one the escape sequences stay as text, because such a sequence can have a word in it."""
    if text.isprintable():
        return {plain(text)}
    bare = ESCAPE.sub("", text)
    return {plain(bare), plain("".join(one for one in bare if one.isprintable() or one == "\u00a0")), plain(text)}


def digest(word):
    return hashlib.sha256(word.encode("utf-8", "replace")).hexdigest()


def found(text):
    """Whether one of the private words is in this text. Which one is told to nobody."""
    its = hashes()
    return any(digest(one) in known for form in forms(text) for length, known in its.items() for one in {form[at:at + length] for at in range(len(form) - length + 1)})


def own(name):
    """Whether this is the server's own name, as $OWN_NAME has its hash. Without one no name is it."""
    name = plain(name)
    return os.environ.get("OWN_NAME", "") == f"{len(name)} {digest(name)}"


def text_of(value):
    """All that a value of JSON says, names and numbers too, in its order."""
    if isinstance(value, dict):
        return " ".join(f"{text_of(name)} {text_of(one)}" for name, one in value.items())
    return " ".join(map(text_of, value)) if isinstance(value, list) else str(value)


def make(source, target):
    for path in (source, target):
        if path.resolve().is_relative_to(ROOT):
            sys.exit("neither the list nor its hashes may lie in this repository")
    if target.name != NAME:
        sys.exit(f"the file with the hashes has to be called {NAME}, so that this repository never takes it")
    import now  # Here, because now.py itself reads this file.
    # What each clean now.json says. A word of the list that is in it would end all crashes with the first one.
    example = (ROOT / "site/tests/live-example.json").read_text(encoding="utf-8")
    usual = [plain(text) for text in (example, text_of(json.loads(example)), now.plan.text(), *now.WHYS, *now.STATES, *now.news.RESULTS)]
    made = set()
    try:
        rows = source.read_text(encoding="utf-8").splitlines()
    except OSError:
        sys.exit("the list cannot be read")
    for number, row in enumerate(rows, 1):
        word = plain(row.split("\t")[0])
        if not word:
            continue
        if len(word) < (SHORT_NUMBER if NUMBER.fullmatch(word) else SHORT):
            sys.exit(f"line {number} is so short that it can be in a clean file by chance, and that would end all crashes")
        if any(word in text for text in usual):
            sys.exit(f"line {number} is in every clean file, so it would end all crashes")
        made.add(f"{len(word)} {digest(word)}")
    if not made:
        sys.exit("the list has no word")
    new = target.with_name(NAME + ".new")
    new.unlink(missing_ok=True)
    with open(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8", newline="\n") as file:
        file.writelines(one + "\n" for one in sorted(made))
    os.replace(new, target)
    print(f"{len(made)} hashes")
    return 0


def main(words):
    if len(words) == 2 and words[0] == "own":
        rows = Path(words[1]).read_text(encoding="utf-8").split()
        if len(rows) != 1:
            sys.exit("the file has to have one name and nothing else")
        print(f"{len(plain(rows[0]))} {digest(plain(rows[0]))}")
        return 0
    if len(words) != 3 or words[0] != "make":
        sys.exit(__doc__)
    return make(Path(words[1]), Path(words[2]))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
