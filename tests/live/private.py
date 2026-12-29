#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The words that may stand nowhere, as their SHA-256 hashes, so that the words themselves never lie on a rented server.

  private.py make <list> <hashes>    on my own computer: writes the hashes of a list as tests/metal/clean.py reads it, one <word> or
                                     <word><tab><what to write> on each line. Neither file may lie in this repository

A hash is no lock: short words and addresses can be found back from theirs. So the file with them always has the name NAME, which .gitignore leaves
out and a test looks for, and on the server only its owner can read it (mode 600). With other rights it is not taken.

$PRIVATE_HASHES names that file. Each hash is of one word or phrase in small letters, with one space where the list has any room.

A text is looked through in the same form. It falls into runs of letters and runs of digits, and each stretch of up to MOST such runs is hashed
with the signs between them as they stand. So a word is found with a sign or a number beside it, and a phrase of two or three words is found
also when it goes on in the next line of the console. A word inside a longer one is not found.

Without the file, or with one that is empty, has a line that is no hash or can be read by others, nothing is called clean: `found` raises NoList."""
import hashlib
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
NAME = "private-hashes.txt"
MOST = 16  # runs in one word or phrase. An address with four numbers has 4 of them, three words with a hyphen in each have 6.
RUN = re.compile(r"[^\W\d_]+|\d+")
HASH = re.compile(r"[0-9a-f]{64}")


class NoList(Exception):
    """Nobody can say whether a private word is in it."""


def hashes():
    path, lines = os.environ.get("PRIVATE_HASHES"), []
    try:
        if path and (os.name != "posix" or not Path(path).stat().st_mode & 0o077):
            lines = Path(path).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        pass
    if not lines or not all(HASH.fullmatch(line) for line in lines):
        raise NoList("PRIVATE_HASHES has to name the file with the hashes of the private words, and only its owner may read it (mode 600)")
    return frozenset(lines)


def plain(text):
    return " ".join(text.lower().split())


def stretches(text):
    text = plain(text)
    runs = [run.span() for run in RUN.finditer(text)]
    for at, (start, _) in enumerate(runs):
        for _, end in runs[at:at + MOST]:
            yield text[start:end]


def found(text):
    """Whether one of the private words is in this text. Which one is told to nobody."""
    its = hashes()
    return any(hashlib.sha256(one.encode()).hexdigest() in its for one in stretches(text))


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
        sys.exit(f"the file with the hashes has to be called {NAME}, so that no repository takes it")
    import now  # Here, because now.py itself reads this file.
    # What each clean now.json says. A word of the list that is in it would end all crashes with the first one.
    usual = {*stretches((ROOT / "site/tests/live-example.json").read_text(encoding="utf-8")), *(one for why in now.WHYS for one in stretches(why)), *map(plain, (*now.STATES, *now.news.RESULTS))}
    made = set()
    try:
        rows = source.read_text(encoding="utf-8").splitlines()
    except OSError:
        sys.exit("the list cannot be read")
    for number, row in enumerate(rows, 1):
        if not row.strip():
            continue
        word = plain(row.split("\t")[0])
        runs = [run.span() for run in RUN.finditer(word)]
        if not 1 <= len(runs) <= MOST:
            sys.exit(f"line {number} has no letter and no digit, or more than {MOST} runs of them")
        word = word[runs[0][0]:runs[-1][1]]  # A sign before or after it is not looked for.
        if word in usual:
            sys.exit(f"line {number} is in every clean file, so it would end all crashes")
        made.add(hashlib.sha256(word.encode()).hexdigest())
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
    if len(words) != 3 or words[0] != "make":
        sys.exit(__doc__)
    return make(Path(words[1]), Path(words[2]))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
