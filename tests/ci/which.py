#!/usr/bin/env python3
"""Which tests ran, by name. Two numbers can agree while one test ran twice and another one did not run at all.

which.py playwright <file>                what Playwright's json reporter wrote, as lines "<how it ended><tab><name>"
which.py share <every> <listed> <ran>     Such lines of three kinds: every test there is, those that a part has to run, and how they ended.
                                          Prints what the part tells the last job: a hash of all names, how many there are, and which of
                                          them passed here, by their places in the sorted list
which.py whole <said> <part>...           <said> is the JSON object with what the parts told. Is each test in exactly one of them?

$AYW_WHAT is what the messages call one of them, when it is no test: secrets.sh compares the commits that it read. With AYW_NONE=1 a part can
have none of them: it says "none", and the others have to have all.

A test that does not pass ends this with 1, also when it was only skipped. tests/ci/pytest_told.py writes the same lines for pytest."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys

# What the page has to be built with first. Each part runs these, so they are in no list, but they have to pass.
FIRST = re.compile(r"\S+ \S+\.setup\.ts:")
WHAT = os.environ.get("AYW_WHAT") or "test"
NONE = os.environ.get("AYW_NONE") == "1"
ENDED = dict(failed="failed", skipped="was skipped", flaky="was flaky", listed="did not run", xfailed="failed as expected", xpassed="passed against expectation")


def playwright(file):
    told = json.loads(Path(file).read_text(encoding="utf-8"))
    if told.get("errors"):
        sys.exit("Playwright says: " + told["errors"][0].get("message", "an error without words"))

    def specs(suite):
        for inner in suite.get("suites", []):
            yield from specs(inner)
        yield from suite.get("specs", [])
    for spec in specs(told):
        for test in spec["tests"]:
            match [result["status"] for result in test["results"]]:
                case []:
                    how = "listed"
                case ["passed"] if test["status"] == "expected":
                    how = "passed"
                case ["skipped"]:
                    how = "skipped"
                case [_]:
                    how = "failed"
                case _:
                    how = "flaky"
            title = " ".join(spec["title"].split())
            print(f"{how}\t{test['projectName']} {spec['file']}:{spec['line']}:{spec['column']} {title}")


def rows(file, ran=False):
    """The tests in such a file, each with how it ended, without those that every part runs first."""
    found = {}
    for line in Path(file).read_text(encoding="utf-8").splitlines():
        how, _, name = line.partition("\t")
        if FIRST.match(name):
            if ran and how != "passed":
                sys.exit(f"what comes before the tests {ENDED.get(how, how)}: {name}")
        elif name in found:
            sys.exit(f"two tests have one name: {name}")
        else:
            found[name] = how
    return found


def places(numbers):
    """1, 2, 3, 7 as 1-3,7"""
    runs = []
    for n in numbers:
        if runs and runs[-1][1] == n - 1:
            runs[-1][1] = n
        else:
            runs.append([n, n])
    return ",".join(str(a) if a == b else f"{a}-{b}" for a, b in runs)


def share(every, listed, ran):
    every, listed, ran = sorted(rows(every)), rows(listed), rows(ran, ran=True)
    if not listed and not NONE:
        sys.exit(f"there is no {WHAT}")
    for name, how in ran.items():
        if how != "passed":
            sys.exit(f"a {WHAT} {ENDED.get(how, how)}: {name}")
    for one, other, why in ((listed, ran, f"a {WHAT} did not run"), (ran, listed, f"a {WHAT} ran that was not listed"), (ran, every, f"a {WHAT} is not in the whole list")):
        if gone := sorted(set(one) - set(other)):
            sys.exit(f"{why}: {gone[0]}")
    digest = hashlib.sha256("\n".join(every).encode()).hexdigest()
    print(digest, len(every), places(n for n, name in enumerate(every, 1) if name in ran) or "none")


def whole(said, parts):
    said, where, lists = json.loads(said or "{}"), {}, set()
    for part in parts:
        told = re.fullmatch(r"([0-9a-f]{64}) (\d+) (none|\d+(?:-\d+)?(?:,\d+(?:-\d+)?)*)", str(said.get(part, "")))
        if not told or told[3] == "none" and not NONE:
            sys.exit(f"the part {part} did not say which {WHAT}s it ran: '{said.get(part, '')}'")
        lists.add(told.groups()[:2])
        for run in told[3].split(",") if told[3] != "none" else []:
            first, _, last = run.partition("-")
            if int(last or first) < int(first):
                sys.exit(f"the part {part} did not say which {WHAT}s it ran: '{run}'")
            for n in range(int(first), int(last or first) + 1):
                where.setdefault(n, []).append(part)
    if len(lists) != 1:
        sys.exit(f"the parts do not agree which {WHAT}s there are")
    count = int(lists.pop()[1])
    if twice := [n for n in sorted(where) if len(where[n]) > 1]:
        sys.exit(f"the {WHAT} at place {twice[0]} of the sorted list ran in {' and in '.join(where[twice[0]])}")
    if other := sorted(set(range(1, count + 1)) ^ set(where)):
        sys.exit(f"{len(set(range(1, count + 1)) & set(where))} of {count} {WHAT}s ran. At place {other[0]} of the sorted list is one that is in no part")
    print(f"{len(where)} of {count} {WHAT}s")


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["playwright", file]:
            playwright(file)
        case ["share", every, listed, ran]:
            share(every, listed, ran)
        case ["whole", said, *parts] if parts:
            whole(said, parts)
        case _:
            sys.exit(__doc__)
