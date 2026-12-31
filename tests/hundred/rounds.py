#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Counts each round of a folder again with count.py, which reads the raw files of a round alone.

  rounds.py <folder>

One line for each round-<n>: HELD, or what is not so. count.py counts trials without a crash too. Here a round is held only when its files have as
many panics as the plan has crashes for a round, no other silence is as long as one at a panic, and the machine looked at its memory. They also have to be
of that round and of no other: the start of the machine, the silences and the times have to be those that the loop wrote down, and the record of the loaded
machine, which count.py does not read, has to say that all is there. No two rounds may have the same raw file. How many rounds there have to be stands in the plan of the folder, before.md, which was public before the first one. The last line says how many there are, and ends
with HELD when each of them is held, else with LOST. Exit code: 0 all held, 1 not all, 2 a round of the plan is not here or lacks a file, there is one
that the plan does not have, no plan is here or it says two numbers, or a round has a file that cannot be read."""
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import json
import lzma
from pathlib import Path
import re
import struct
import subprocess
import sys

COUNT = Path(__file__).resolve().with_name("count.py")
# What count.py reads of a round.
RAW = ("console-*.txt", "asks.txt", "listens.txt", "asks.pcap", "listens.pcap", "numbers.txt", "panics.txt")
OWN = ("rounds.jsonl", "rounds.txt", "meta.json", "third-count.txt")  # What the loop and the third counter wrote down of the same round.
LOAD = ("load/ask.json", "load/rows.jsonl", "load/word.txt")  # And the program that asked the loaded machine.
PORT = re.compile(r"^(asks|listens) TCP \S+/(\d+) to ", re.M)  # Of third-count.txt: the caller's port of each connection.
THIRD = re.compile(r"^(?:asks|listens) first Linux (\S+) program (\S+)$", re.M)
ANSWER = re.compile(r"^\d+ (\d+) \d+ \d+ \d+ ([0-9a-f-]{36}) ([0-9a-f]{16}) ", re.M)  # A line of asks.txt or listens.txt: when it came, and both starts.
DYING, LONG = 1000, 600  # ms, as in count.py: so long after a panic a last line can still come, and a longer wait is a silence.
# A line of rounds.txt: when the crash was, and what the load had come to some time after it.
TOLD = re.compile(r"^ *\d+  panic (\S+) .*?, ([\d,]+) numbers and ([\d,]+) MiB of the load", re.M)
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


def raw(folder, name):
    """What is in this file, also when it is packed."""
    for end, opens in (("", open), (".xz", lzma.open), (".gz", gzip.open)):
        if (path := Path(folder) / (name + end)).is_file():
            with opens(path, "rb") as file:
                return file.read()
    raise FileNotFoundError(name)


def text(folder, name):
    """The same as text, with the line endings of Linux also where git or an editor has written those of Windows."""
    return raw(folder, name).decode().replace("\r\n", "\n")


def each(look, paths):
    """What look says of each round. One with files that cannot be read ends the program with 2, and is named."""
    found = []
    for path in paths:
        try:
            found.append(look(path))
        except Exception as error:  # Whatever is wrong with a file: a round that cannot be read is never held.
            refuse(f"{path.name}: its files cannot be read ({type(error).__name__}), so nothing is counted")
    return found


def run(main, folder):
    """main(folder), and an end with 2 in place of a traceback when a file of the series cannot be read."""
    try:
        return main(folder)
    except Exception as error:
        refuse(f"{folder}: its files cannot be read ({type(error).__name__}: {error}), so nothing is counted")


def day(text):
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def moments(folder, rows):
    """When this round began and when each of its crashes was, in s since 1970. rounds.jsonl has only the time of the day, and meta.json the day."""
    began = day(json.loads(text(folder, "meta.json"))["utc"])
    crashes = [datetime.combine(began.date(), datetime.strptime(row["panic_utc"], "%H:%M:%S.%f").time(), timezone.utc) for row in rows]
    return began.timestamp(), [(crash + timedelta(days=crash < began)).timestamp() for crash in crashes]


def captured(data):
    """How long a file of packets goes on, in s, and the port of the caller, who sent the first one. Its clock begins at 0."""
    at, times = 24, []
    while at < len(data):
        seconds, rest, kept, _ = struct.unpack_from("<4I", data, at)
        times.append(seconds + rest / 1e9)
        at += 16 + kept
    return times[-1] - times[0], struct.unpack_from(">H", data, 40 + (data[40] & 15) * 4)[0]


def in_ledger(folder, began, crashes):
    """Whether its series says that this round was played then: HELD, or what is not so. series.txt has the begin of each round, and its end with its
    word. A series without it has starts.txt, and there the one start that it had. No two series here were played at the same time."""
    home, name = Path(folder).parent, Path(folder).name
    if (home / "series.txt").is_file():
        said = [line.split(None, 2) for line in text(home, "series.txt").splitlines()]
        its = [(what.strip(), day(at).timestamp()) for at, whose, what in (words for words in said if len(words) == 3) if whose == name]
        # A round that did not begin is started again, so its last start counts. All else that the series says of it has to be that: a second end speaks against it.
        fits = [what for what, _ in its[-2:]] == ["begins", "ended: HELD"] and all(what == "begins" or what.startswith("ended: NOT BEGUN") for what, _ in its[:-2])
        spans = [(its[-2][1], its[-1][1])] if fits else []
    else:
        starts = [line for line in text(home, "starts.txt").splitlines() if re.match(r"\d+ ", line)] if (home / "starts.txt").is_file() else []
        times = [day(at).timestamp() for at in re.findall(r"\b\d{4}-\d\d-\d\dT\S+Z\b", starts[0])[:3]] if len(starts) == 1 else []
        spans = [tuple(times[1:])] if len(times) == 3 else []  # written, begins at the earliest, ended
    if not spans:
        return "its series does not say when it was played, and that it was held"
    return "HELD" if any(begin <= began and max(crashes) <= end for begin, end in spans) else "its series says that it was played at another time"


def tied(folder, rows):
    """Whether the raw files that the counters read are those of this round: HELD, or what does not fit. rows: its rounds.jsonl, which the loop wrote.
    Both connections and the third counter name the start of the machine and of its program that meta.json has. The server's console names no other
    machines than the two of meta.json, and says at each panic that the asked one goes on. (For the loaded one another line stands in the middle of these
    words in two held rounds.) At each panic both connections have the silence that the loop measured, and the panics are as far apart as the loop says.
    In rented-10 to rented-15 all silences fit to half a millisecond."""
    meta = json.loads(text(folder, "meta.json"))
    start, machine = meta["start"], meta["machine"]
    panics = [list(map(int, line.split()[:2])) for line in text(folder, "panics.txt").splitlines()]
    if type(start) is not list or [type(one) for one in start] != [str, str]:
        return "its meta.json names no start of the machine"
    if not rows or len(panics) != len(rows):
        return "its panics are not those of its rounds.jsonl"
    began, crashes = moments(folder, rows)
    if (word := in_ledger(folder, began, crashes)) != "HELD":
        return word
    console = "".join(path.read_text(encoding="utf-8", errors="replace") for path in sorted(Path(folder).glob("console-?.txt")))
    if set(re.findall(r"\bmch_[0-9a-f]{20}\b", console)) - {machine, meta["loaded_machine"]} or console.count(f" machine {machine} goes on") != len(rows):
        return "its console is that of other machines, or does not say after each panic that this one goes on"
    if THIRD.findall(text(folder, "third-count.txt")) != [tuple(start)] * 2:
        return "third-count.txt is of another start of the machine than its meta.json says"
    third = [(name, int(port)) for name, port in PORT.findall(text(folder, "third-count.txt"))]
    ports = [port for _, port in third]
    if [name for name, _ in third] != ["asks", "listens"] or meta["connections"] != ports or any(row["connections"] != ports for row in rows):
        return "its meta.json, its rounds.jsonl and its third-count.txt have not the same two connections"
    for name, key, port in zip(("asks", "listens"), ("silent_ms", "listener_silent_ms"), ports):
        answers = ANSWER.findall(text(folder, f"{name}.txt"))
        if {(boot, program) for _, boot, program in answers} != {tuple(start)}:
            return f"{name}.txt is from another start of the machine than its meta.json says"
        came = [int(at) for at, _, _ in answers]
        length, caller = captured(raw(folder, f"{name}.pcap"))
        if caller != port or not abs(length - (came[-1] - came[0]) / 1e9) <= 1:
            return f"{name}.pcap has another connection than its meta.json and its {name}.txt"
        silences = [(begin, end) for begin, end in zip(came, came[1:]) if (end - begin) / 1e6 > LONG]
        for (before, seen), row in zip(panics, rows):
            found = next((one for one in silences if one[0] <= seen + DYING * 10**6 and one[1] >= before), None)
            if not found or not abs((found[1] - found[0]) / 1e6 - row[key]) <= 1:
                return f"the silences in {name}.txt are not those of its rounds.jsonl"
            silences.remove(found)
    if any(not abs((panics[at + 1][0] - panics[at][0]) / 1e9 - (crashes[at + 1] - crashes[at])) <= 0.1 for at in range(len(rows) - 1)):
        return "its panics are not as far apart as its rounds.jsonl says"
    return "HELD"


def loaded(folder, rows):
    """What the record of the loaded machine says: HELD, or what is not so. Neither count.py nor the third counter reads it. ask.json is what the program
    that asked that machine wrote down at its end (results/rented-9/programs/loads.py): over one connection it had numbers confirmed, and then the machine
    read all of them again from its own disk. rows.jsonl has how many were confirmed, once a second. Its times have to be those of this round's crashes."""
    said, seen = json.loads(text(folder, "load/ask.json")), [json.loads(line) for line in text(folder, "load/rows.jsonl").splitlines()]
    numbers = [said[name] for name in ("confirmed", "written", "rows", "wrong", "mib", "direct", "processes")] + [one[name] for one in seen for name in ("confirmed", "mib")]
    if any(type(one) is not int or one < 0 for one in numbers):
        return "a number in its record is no count"
    if said["end"] != "whole" or said["processes"] != 1:
        return "its connection ended, or another program answered on it"
    if said["direct"] != 1:
        return "its numbers were not read again from its disk"
    if said["wrong"] or not said["confirmed"] == said["written"] == said["rows"] > 0:
        return "a confirmed number is missing or wrong"
    word = f"HELD {said['confirmed']:,} numbers confirmed over one connection by one start of the program, all on the disk and none wrong, beside {said['mib']:,} MiB written"
    if text(folder, "load/word.txt").strip() != word:
        return "its load/word.txt says something else"
    # The program waits 5 ms before each number, so no second has more than 200. Its last look at the count is about a second old.
    steps = list(zip(seen, seen[1:]))
    if not steps or not seen[0]["confirmed"] or not 0 <= said["confirmed"] - seen[-1]["confirmed"] <= 400 or not 0 <= said["mib"] - seen[-1]["mib"] <= 100 or not all(
            0 < after["confirmed"] - one["confirmed"] <= 200 * (after["at"] - one["at"]) + 1 and one["mib"] <= after["mib"] for one, after in steps):
        return "its count of each second does not fit"
    (began, crashes), gap, late = moments(folder, rows), said["gap"], DYING / 1000
    over = [[crash for crash in crashes if one["at"] <= crash + late and crash <= after["at"]] for one, after in steps]
    if not began <= seen[0]["at"] < min(crashes) or not max(crashes) < seen[-1]["at"] or not all(any(crash in its and after["at"] - one["at"] > 1.5 for its, (one, after) in zip(over, steps)) for crash in crashes):
        return "its times are not those of this round's crashes"
    if not gap["start"] < gap["end"] or not any(gap["start"] <= crash + late and crash <= gap["end"] for crash in crashes) or type(gap["before"]) is not int or not all(
            one["confirmed"] <= gap["before"] if one["at"] <= gap["start"] else one["at"] >= gap["end"] and gap["before"] <= one["confirmed"] for one in seen):
        return "its longest silence is not at a crash of this round"
    # It looks once a second when a number is confirmed. So two looks are at most as far apart as the longest silence and one second more: 0.994 s in all
    # 114 rounds of rented-10 to rented-15 with a crash. Without a crash between them the largest step there is 1.46 s.
    if any(len(its) > 1 or not after["at"] - one["at"] <= min(3 if not its else 60, gap["end"] - gap["start"] + 1.5) for its, (one, after) in zip(over, steps)):
        return "its count of each second does not fit"
    # The loop read the count shortly before each crash, and once more after it had looked at the server's memory for a minute. Both stand in rounds.jsonl, and
    # the second in rounds.txt too. Each time one of the samples has the same two numbers.
    told = [(at, [int(numbers.replace(",", "")), int(mib.replace(",", ""))]) for at, numbers, mib in TOLD.findall(text(folder, "rounds.txt"))]
    if told != [(row["panic_utc"], [row["load_confirmed"][1], row["load_mib"][1]]) for row in rows]:
        return "its rounds.txt and its rounds.jsonl tell of other crashes or counts"
    for row, last, crash, following in zip(rows, [began, *crashes], crashes, [*crashes[1:], float("inf")]):
        for at, begin, end in ((0, last, crash + late), (1, crash + 60, following)):
            if [row["load_confirmed"][at], row["load_mib"][at]] not in [[one["confirmed"], one["mib"]] for one in seen if begin <= one["at"] <= end]:
                return "its count of each second is not what the loop read of it"
    return "HELD"


def own(folder):
    """Whether what is on file of both machines belongs to this round and says that all is there: HELD, or the first thing that is not so."""
    need(folder, *OWN, *LOAD)
    for what, look in (("the asked machine", tied), ("the loaded machine", loaded)):
        try:
            word = look(folder, [json.loads(line) for line in text(folder, "rounds.jsonl").splitlines()])
        except Exception as error:
            word = f"its files cannot be read ({type(error).__name__})"
        if word != "HELD":
            return f"{what}: {word}"
    return "HELD"


def repeated(paths):
    """Ends the program with 2 when two rounds have the same raw file or the same start of their machine: then one of them has the evidence of the other."""
    first = {}
    for path in paths:
        for name in (*RAW, *OWN, "load/ask.json", "load/rows.jsonl"):
            for file in sorted(one for end in ("", ".xz", ".gz") for one in path.glob(name + end) if one.is_file()):
                plain = re.sub(r"\.(?:xz|gz)$", "", file.relative_to(path).as_posix())
                try:
                    what = raw(path, plain)
                except Exception:
                    what = file.read_bytes()
                marks = [(plain, hashlib.sha256(what).digest())] if what else []
                if name == "meta.json":
                    try:
                        marks.append(("start of the machine", "".join(json.loads(what)["start"])))
                    except Exception:
                        pass  # It names none, and such a round is not held.
                for mark in marks:
                    if first.setdefault(mark, path.name) != path.name:
                        refuse(f"{first[mark]} and {path.name} have the same {mark[0]}, so nothing is counted")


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
    repeated([folder / name for name in names])
    return [folder / name for name in names], f"The plan has {many} rounds, and all {len(names)} are here."


def last_word(done, many):
    """The last line that count.py said, whole: HELD only when it ended with 0 and the round has what it has to have. A program that ended in another
    way than with 0 (held), 1 (lost) or 2 (not counted), or that said nothing, has no word."""
    line = (done.stdout.strip().splitlines() or [""])[-1].strip()
    if done.returncode not in (0, 1, 2) or not line or (done.returncode and line == "HELD"):
        return f"no word, count.py ended with {done.returncode}" + "".join(f": {line}" for line in done.stderr.strip().splitlines()[-1:])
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
        panics = next((line for line in done.stdout.splitlines() if line.startswith("The servers panicked ")), None)
        if done.returncode not in (0, 1) or not panics:
            print(f"{path.name}: count.py ended with {done.returncode}: {((done.stderr or done.stdout).strip().splitlines() or ['it said nothing'])[-1]}")
            return 2
        missing, word = lacks(done.stdout, many), last_word(done, many)
        if word == "HELD" and (fits := own(path)) != "HELD":
            missing, word = [fits], "LOST"
        held += word == "HELD"
        print(f"{path.name}: {'LOST: ' + ', '.join(missing) if missing else word}. {panics}")
    print(plan)
    print(f"{held} of {len(rounds)} rounds: {'HELD' if held == len(rounds) else 'LOST'}")
    return 0 if held == len(rounds) else 1


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(run(main, sys.argv[1]))
