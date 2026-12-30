#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Who logged in to the server while a round ran. pair.sh asks the server's own journal for the logins since one fixed moment, before the round and
after it, and this compares the two.

  logins.py <fingerprint of the asking server's key> <folder of the round> <whole, or how the last reading ended> <file before> <file after>

Every line that was not there before the round is one of the round, wherever it stands and whatever its time says. The number of those with another
key is printed. logins.txt in the folder has all of them, without addresses and fingerprints, and at its end whether the journal's continuity held:
the last reading was whole, each line from before the round is still there, and the asking server's own logins are there before each crash and after
the last one. When something of it is missing it says NOT KNOWN, and this ends with 3. A crash can take the lines of the seconds before it, and
that alone shows in no way."""
from pathlib import Path
import re
import sys
import time

LOGIN = re.compile("Accepted |ROOT LOGIN|LOGIN ON")


def crashes(folder):
    """When each crash was, by the ordinary clock. panics.txt has the raw one of this computer."""
    path = folder / "panics.txt"
    ahead = time.time() - time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW) / 1e9
    return [int(line.split()[1]) / 1e9 + ahead for line in (path.read_text().splitlines() if path.exists() else [])]


def at(line):
    try:
        return float(line.split()[0])
    except ValueError:
        return 0.0


def main(own, folder, ended, before, after):
    folder = Path(folder)
    lines = lambda path: [line for line in Path(path).read_text(errors="replace").splitlines() if LOGIN.search(line)]
    old, there = lines(before), lines(after)
    new = sorted(set(there) - set(old), key=at)
    foreign = [line for line in new if own not in line]
    mine = [at(line) for line in new if own in line]
    missing = [] if ended == "whole" else [f"the last reading {ended}"]
    if gone := set(old) - set(there):
        missing.append(f"{len(gone)} of {len(set(old))} lines from before the round are gone")
    begin = max(map(at, old), default=0)
    for number, crash in enumerate(crashes(folder), 1):
        if not any(begin < moment < crash for moment in mine):
            missing.append(f"no login of the server that asks before crash {number}")
        begin = crash
    if not any(moment > begin for moment in mine):
        missing.append("no login of the server that asks at the end")
    hidden = [re.sub(r"SHA256:[A-Za-z0-9+/=]+", "(ANOTHER KEY)", re.sub(r" from \S+", " from (address)", line.replace(own, "(the key of the server that asks)"))) for line in new]
    word = f"NOT KNOWN: {'; '.join(missing)}. So a login by hand could be missing here too" if missing else "CONTINUITY HELD"
    (folder / "logins.txt").write_text("".join(f"{line}\n" for line in [*hidden, f"{len(foreign)} of {len(new)} logins with another key than that of the server that asks", word]))
    print(len(foreign))
    return 3 if missing else 0


if __name__ == "__main__":
    if len(sys.argv) != 6:
        sys.exit(__doc__)
    sys.exit(main(*sys.argv[1:]))
