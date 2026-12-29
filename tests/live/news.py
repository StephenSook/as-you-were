#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""One judged round as its entry in now.json, the file that the live page reads.

  news.py <folder of the round> <its number>     prints the entry

The word comes from word.txt. The numbers come from the raw files and not from the loop that played the round:

  longest_silence_ms   the longest time without an answer on any of the three connections. Of one that never spoke again it is the time until
                       its end was noticed. null when that is not known
  connections_open     how many of the three were open to the end and had an answer after the panic
  confirmed_missing    how many numbers the loaded machine had confirmed that were not on its disk at the end, or were wrong there. null when
                       they could not be read again from the disk itself
  console              the lines of the server's console that console.py lets through

`check` is the last gate: an entry has these fields, of these types, and nothing else. A line of the console with an address, the name of a
computer, a key or an id in it is refused, and so is all that tests/metal/clean.py takes out of a file. An entry with a private word in it, wherever
it stands, is refused with a reason of its own, because that ends all later crashes. private.py knows those words by their hashes alone. The
reason for a refusal never has the word itself in it."""
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "hundred"), str(HERE.parent / "metal")]
import clean  # noqa: E402
import console  # noqa: E402
import count  # noqa: E402
import plan  # noqa: E402
import private  # noqa: E402

RESULTS = ("HELD", "NOT HELD", "LOST", "NOT BEGUN")
CONNECTIONS = 3
KEYS = ("slot_utc", "result", "longest_silence_ms", "connections_open", "connections_total", "confirmed_missing", "console", "files")
HOUR = 3_600_000  # ms. No round takes so long.
LINES, SIGNS = 40, 200  # So many lines of a console, and so long ones.
MACHINE = re.compile(r"\bmch_[0-9a-f]{20}\b")  # virtax's name of a machine. A round makes its machines anew, so it leads nowhere.
COMPUTER = re.compile(r"(?i)(?<![\w.-])[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9-]+)*\.[a-z]{2,}(?![\w-])")
# Eight signs of base 16 can be an address too, and so can a number of ten digits.
KEY = re.compile(r"(?i)(?<![0-9a-z])(?:0x)?[0-9a-f]{8,}(?![0-9a-z])|[0-9a-z+/_=-]{20,}|-----|\b(?:ssh|ecdsa|sk)-[a-z0-9]|\b(?:gh[opsu]|github_pat)_|\bakia|\beyj")


class Refused(ValueError):
    """This may not go out, or it says two things that do not go together."""


class Private(Refused):
    """A private word is in it. Which one is not said."""


def forbidden(text):
    """What is in this text that may not leave, by its kind, or None."""
    bare = MACHINE.sub("", text)
    for what, kind in (("an address", console.ADDRESS), ("the name of a computer", COMPUTER), ("a key or an id", KEY)):
        if kind.search(bare):
            return what
    if private.found(text):
        return "a private word"
    return next(("something that clean.py takes out" for _ in clean.places(text, ())), None)


def may(line):
    """Whether the page may show this line of a console."""
    # Plain signs alone. A colour or a control character can split an address or a key, so that nothing here would see it.
    return type(line) is str and len(line) <= SIGNS and line.isascii() and line.isprintable() and console.shown(line) == [line] and not forbidden(line)


def number(value, most):
    return type(value) is int and 0 <= value <= most


def check(one):
    """Raises Refused when this is no entry that may go out, and Private when a private word is in it."""
    if private.found(private.text_of(one)):
        raise Private("a private word is in it")
    if type(one) is not dict or set(one) != set(KEYS):
        raise Refused("the entry has other fields than the page knows")
    silence, its_open, missing, lines = one["longest_silence_ms"], one["connections_open"], one["confirmed_missing"], one["console"]
    files = re.fullmatch(r"results/live-1/round-([1-9]\d?)", one["files"]) if type(one["files"]) is str else None
    try:
        plan.seconds(one["slot_utc"])
        slot = True
    except (TypeError, ValueError):
        slot = False
    for good, name in ((slot, "slot_utc"), (type(one["result"]) is str and one["result"] in RESULTS, "result"), (silence is None or number(silence, HOUR), "longest_silence_ms"),
                       (one["connections_total"] == CONNECTIONS and type(one["connections_total"]) is int, "connections_total"),
                       (its_open is None or number(its_open, CONNECTIONS), "connections_open"), (missing is None or number(missing, 10**9), "confirmed_missing"),
                       (type(lines) is list and len(lines) <= LINES and all(map(may, lines)), "console"), (files and int(files[1]) <= plan.SLOTS, "files")):
        if not good:
            raise Refused(f"the field {name} has something that may not go out")
    if one["result"] == "HELD" and not (silence is not None and its_open == CONNECTIONS and missing == 0 and sum("Kernel panic" in line for line in lines) == 1):
        raise Refused("the word is HELD, and the files do not say so")
    if one["result"] == "NOT BEGUN" and (silence, its_open, missing, lines) != (None, None, None, []):
        raise Refused("a round that did not begin has no numbers")


def bare(result, its_number, slot):
    """An entry with the word alone."""
    return dict(slot_utc=slot, result=result, longest_silence_ms=None, connections_open=None, connections_total=CONNECTIONS, confirmed_missing=None, console=[],
                files=f"results/live-1/round-{its_number}")


def connection(folder, name, panic):
    """Whether this one was open to the end, and its longest silence in ms."""
    rows = [row.split(" ", 3) for row in count.read(folder, f"{name}.txt").decode().splitlines()]
    came, answers = [int(row[1]) for row in rows], [int(row[1]) for row in rows if count.LINE.fullmatch(row[3])]
    in_order = count.LINE.fullmatch(rows[-1][3]) if name == "asks" else rows[-1][3] == "stopped"
    return bool(in_order and answers and answers[-1] > panic), max((b - a for a, b in zip(came, came[1:])), default=0) / 1e6


def load(folder):
    """The same of the connection to the loaded machine, whose silence is known only when it did not end, and how many confirmed numbers are missing."""
    said = json.loads((folder / "load/ask.json").read_text(encoding="utf-8"))
    its_open = said["end"] == "whole" and said["processes"] == 1
    missing = max(said["confirmed"] - said["rows"], 0) + said["wrong"] if said["end"] == "whole" and said["direct"] == 1 else None
    return its_open, (said["gap"]["end"] - said["gap"]["start"]) * 1000 if its_open else None, missing


def of(what, *words):
    """What these files say, or None when they are not there or are none of these."""
    try:
        return what(*words)
    except (OSError, ValueError, KeyError, IndexError, TypeError, EOFError):
        return None


def panics(folder):
    """When the server panicked, as panics.py saw it."""
    return [int(line.split()[1]) for line in (folder / "panics.txt").read_text(encoding="utf-8").splitlines()]


def console_of(folder):
    """The lines of the console that console.py lets through."""
    return console.shown(of(lambda: (folder / "console-A.txt").read_text(encoding="utf-8", errors="replace")) or "")


def leaked(folder):
    """Whether one of them has a private word in it. The entry leaves that line out. But a console that says such a word where none is looked for is a
    doubt, so slot.py ends all later crashes."""
    return private.found(private.text_of(console_of(Path(folder))))


def measured(folder):
    seen = of(panics, folder) or [0]
    three = [of(connection, folder, "asks", seen[-1]), of(connection, folder, "listens", seen[-1]), of(load, folder)]
    every = [one[1] for one in three if one and one[1] is not None]
    # When one ended whose silence is not known, the longest of the others would say too little. So nothing is said, unless one of those ended too.
    unknown = len(every) < CONNECTIONS and all(one and one[0] for one in three[:2])
    return dict(longest_silence_ms=None if unknown or not every else round(max(every)), connections_open=sum(one[0] for one in three) if all(three) else None,
                confirmed_missing=three[2] and three[2][2], console=[line for line in console_of(folder) if may(line)][:LINES])


def word(folder):
    """The word of the round, as word.txt has it."""
    its = (of(lambda: (folder / "word.txt").read_text(encoding="utf-8")) or "").split(":")[0].strip()
    if its not in RESULTS:
        raise Refused("the round has no word")
    return its


def entry(folder, its_number, slot):
    result, folder = word(folder), Path(folder)
    one = bare(result, its_number, slot) | ({} if result == "NOT BEGUN" else measured(folder))
    if result == "HELD" and len(of(panics, folder) or []) != 1:
        raise Refused("the word is HELD, and the server did not panic once")
    check(one)
    return one


def main(words):
    if len(words) != 2 or not words[1].isdigit() or not 1 <= int(words[1]) <= plan.SLOTS:
        sys.exit(__doc__)
    print(json.dumps(entry(Path(words[0]), int(words[1]), plan.read()["slots"][int(words[1]) - 1]), indent=2))


if __name__ == "__main__":
    main(sys.argv[1:])
