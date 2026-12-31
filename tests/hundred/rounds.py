#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Counts each round of a folder again with count.py, which reads the raw files of a round alone.

  rounds.py <folder>

One line for each round-<n>: HELD, or what is not so. count.py counts trials without a crash too. Here a round is held only when its files have as
many panics as the plan has crashes for a round, no other silence is as long as one at a panic, and the machine looked at its memory. How many rounds
there have to be stands in the plan of the folder, before.md, which was public before the first one. The last line says how many there are, and ends
with HELD when each of them is held, else with LOST. Exit code: 0 all held, 1 not all, 2 a round of the plan is not here or lacks a file, there is one
that the plan does not have, no plan is here or it says two numbers, or a round has a file that cannot be read."""
import json
from pathlib import Path
import re
import subprocess
import sys

COUNT = Path(__file__).resolve().with_name("count.py")
# What count.py reads of a round.
RAW = ("console-*.txt", "asks.txt", "listens.txt", "asks.pcap", "listens.pcap", "numbers.txt", "panics.txt")
# Where the plans of results/rented-10 to rented-15 say how many rounds they have: in a heading, or in bold as a number that is fixed. A plan can say it
# more than once, and then it has to say the same. Each of them takes all that stands where the number has to be, so that none that cannot be read is left out.
HEADING = re.compile(r"^#+ (?:Plan of ([^,:]*?)(?: more)? (?:rounds|crashes)\b|(?:.*[,:] (?:and )?)?([^,:]*?) rounds of [^,:]*? crashes\b)")
FIXED = re.compile(r"(?:The number is (.*?)|(.*?) rounds)(?:,? fixed here)?[,.]?", re.I)
# And how many crashes a round has.
CRASHES = re.compile(r"^(?:#+ .*? rounds of ([^,:]*?) crashes\b|- Each round has (.*?) crash(?:es)?\b)")
WORDS = "one two three four five six seven eight nine ten".split()


def number(word):
    """The number that this word is, or None."""
    return int(word) if word.isdecimal() else WORDS.index(word.lower()) + 1 if word.lower() in WORDS else None


def refuse(why):
    print(why)
    sys.exit(2)


def lines_of(plan):
    """The lines of a plan, each with one space between its words."""
    return [" ".join(line.split()) for line in plan.read_text(encoding="utf-8").splitlines()]


def declared(plan):
    """What stands in each place of the plan that says how many rounds there have to be: a number, or words that are none."""
    lines = lines_of(plan)
    said = [found[1] or found[2] or found[0] for found in map(HEADING.match, lines) if found]
    for part in "\n".join(lines).split("\n\n"):
        part = part.replace("\n", " ")
        for bold in map(str.strip, re.findall(r"\*\*(.+?)\*\*", part)):
            if re.match(r"the number (?:is|of)\b", bold, re.I) or re.search(r"\bfixed here\b", bold, re.I):
                found = FIXED.fullmatch(bold)
                said.append(found and (found[1] or found[2]) or bold)
        said += re.findall(r"(?i)[^.]*\bfixed here\b", re.sub(r"\*\*.+?\*\*", "", part))
    return {words.strip() for words in said}


def planned(folder):
    """How many rounds the folder's own plan has, by each place that says so: one number, more when they differ, or none."""
    plan = Path(folder) / "before.md"
    said = declared(plan) if plan.is_file() else set()
    if unread := sorted(word for word in said if number(word) is None):
        refuse(f"{folder}: the plan (before.md) says {' and '.join(unread)} where a number of rounds has to be, so nothing is counted")
    return sorted(set(map(number, said)))


def crashes_of(folder):
    """How many crashes each round has by the folder's own plan. Ends the program with 2 when it does not say one number."""
    said = {number(found[1] or found[2] or "") for found in map(CRASHES.match, lines_of(Path(folder) / "before.md")) if found}
    if len(said) != 1 or None in said:
        refuse(f"{folder}: the plan (before.md) does not say in one number how many crashes a round has, so nothing is counted")
    return said.pop()


def lacking(folder, files):
    """Which of these files are not here. Each may be packed."""
    return [name for name in files if not any(path.is_file() for end in ("", ".xz", ".gz") for path in folder.glob(name + end))]


def need(folder, *files):
    """Ends the program with 2 when one of them is not here."""
    if gone := lacking(folder, files):
        refuse(f"{folder.name}: without {', '.join(gone)}, so nothing is counted")


def loaded(folder):
    """What the record of the loaded machine says: HELD, or what is not so. Neither count.py nor the third counter reads it. ask.json is what the program
    that asked that machine wrote down at its end (results/rented-9/programs/loads.py): over one connection it had numbers confirmed, and then the machine
    read all of them again from its own disk. rows.jsonl has how many were confirmed, once a second, and cannot have more."""
    ask, rows = (Path(folder) / "load" / name for name in ("ask.json", "rows.jsonl"))
    if gone := [f"load/{path.name}" for path in (ask, rows) if not path.is_file()]:
        refuse(f"{Path(folder).name}: without {', '.join(gone)}, so nothing is counted")
    try:
        said, seen = json.loads(ask.read_text(encoding="utf-8")), [json.loads(line)["confirmed"] for line in rows.read_text(encoding="utf-8").splitlines()]
        if said["end"] != "whole" or said["processes"] != 1:
            return "its connection ended, or another program answered on it"
        if said["direct"] != 1:
            return "its numbers were not read again from its disk"
        if said["wrong"] != 0 or not said["confirmed"] == said["written"] == said["rows"] > 0:
            return "a confirmed number is missing or wrong"
        if not seen or seen != sorted(set(seen)) or seen[-1] > said["confirmed"]:
            return "its count of each second does not fit"
    except (ValueError, KeyError, TypeError) as error:
        return f"its record cannot be read ({type(error).__name__})"
    return "HELD"


def whole(folder, names=None, kinds=("round",), files=()):
    """The folders of all rounds of the plan, and a line that says so. kinds: what the rounds are called before their number, each kind the same number
    of times. names: them in the order in which they were played. files: what each has to have. When one is not here, has not its files or is named
    twice, when there is one more, or when no plan says how many there have to be or it says two numbers, this ends the program with 2."""
    folder, many = Path(folder), planned(folder)
    if not many:
        refuse(f"{folder}: no plan (before.md) says here how many rounds there have to be, so nothing is counted")
    if len(many) > 1:
        refuse(f"{folder}: the plan (before.md) says {' and '.join(map(str, many))} rounds, so nothing is counted")
    many, = many
    ours = [f"{kind}-{count}" for kind in kinds for count in range(1, many // len(kinds) + 1)]
    if names is None:
        names = ours
    twice, unnamed, unknown = sorted({name for name in names if names.count(name) > 1}), sorted(set(ours) - set(names)), sorted(set(names) - set(ours))
    if twice or unnamed or unknown or len(names) != many:
        refuse(f"The plan has {many} rounds, and the order has {len(names)}. Nothing is counted." + (f" Named twice: {', '.join(twice)}." if twice else "") +
               (f" Not named: {', '.join(unnamed)}." if unnamed else "") + (f" Not in the plan: {', '.join(unknown)}." if unknown else ""))
    gone = [name for name in names if not (folder / name).is_dir()]
    more = sorted(path.name for path in folder.iterdir() if path.is_dir() and path.name.startswith(tuple(f"{kind}-" for kind in (*kinds, "round"))) and path.name not in names)
    if gone or more:
        refuse(f"The plan has {many} rounds, and {len(names) - len(gone)} of the {len(names)} that are named are here. Nothing is counted." +
               (f" Not here: {', '.join(gone)}." if gone else "") + (f" Not in the plan: {', '.join(more)}." if more else ""))
    for name in names:
        need(folder / name, *files)
    return [folder / name for name in names], f"The plan has {many} rounds, and all {len(names)} are here."


def last_word(done, many):
    """The last line that count.py said, whole: HELD only when it ended with 0 and the round has what it has to have. A program that ended in another
    way than with 0 (held), 1 (lost) or 2 (not counted), or that said nothing, has no word."""
    line = (done.stdout.strip().splitlines() or [""])[-1].strip()
    if done.returncode not in (0, 1, 2) or not line or (done.returncode and line == "HELD"):
        return f"no word, count.py ended with {done.returncode}"
    return line if done.returncode else ", ".join(lacks(done.stdout, many)) or line


def lacks(said, many):
    """What a round with so many crashes has to have, and count.py does not ask for."""
    found, panics = [], int((re.search(r"^The servers panicked (\d+) times", said, re.M) or [0, 0])[1])
    if not panics:
        found.append("no panic in its files")
    elif any(map(int, re.findall(r" and (\d+) of them were over \d+ ms", said))):
        found.append("a long silence without a panic")
    if panics and panics != many:
        found.append(f"{panics} panic{'s' if panics > 1 else ''} in its files, and the plan has {many}")
    if not int((re.search(r" looked at its memory (\d+) times", said) or [0, 0])[1]):
        found.append("no look at the memory")
    return found


def main(folder):
    if not any(Path(folder).glob("round-*")):
        print(f"{folder}: no folder round-<n>")
        return 2
    rounds, plan = whole(folder, files=RAW)
    held, many = 0, crashes_of(folder)
    for path in rounds:
        done = subprocess.run([sys.executable, "-B", str(COUNT), str(path)], capture_output=True, text=True, encoding="utf-8")
        if done.returncode not in (0, 1):
            print(f"{path.name}: count.py ended with {done.returncode}: {(done.stderr or done.stdout).strip()}")
            return 2
        panics = next(line for line in done.stdout.splitlines() if line.startswith("The servers panicked "))
        missing, word = lacks(done.stdout, many), last_word(done, many)
        held += word == "HELD"
        print(f"{path.name}: {'LOST: ' + ', '.join(missing) if missing else word}. {panics}")
    print(plan)
    print(f"{held} of {len(rounds)} rounds: {'HELD' if held == len(rounds) else 'LOST'}")
    return 0 if held == len(rounds) else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1]))
