# SPDX-License-Identifier: Apache-2.0
"""Whether a machine that crashes its server is kept down, and only that one (tests/rounds/guilty.sh).

    judge.py machine|interrupt <folder>

It goes by what was seen from outside, on the connections to the machines and on the server's console, and by what the
server says of itself. It prints every reason against it, and ends with 1 when there is one."""
import json
from pathlib import Path
import re
import sys

PANIC = re.compile(r"Kernel panic - not syncing: (.*)$", re.M)
WORDS = {"machine": "planted by a test: a call of a machine",
         "interrupt": "planted by a test: an interrupt that came while a machine was at work"}
MACHINES = "asks", "other-1", "other-2"
# As far apart as a time on the server's clock and the same on the caller's may be, in seconds.
CLOCKS = 5
# As long as raise-next counts back (raise/next/src/cause.rs).
WITHIN = 600


def lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def heard(rows, crashes, earliest, latest):
    """Why this machine did not go on as it was, on both connections and through each of these crashes, with its last word
    between these two times. The times of crashes are those of the server's clock, the others those of a caller."""
    for kind in ("tell", "ask"):
        found = [row for row in rows if row["kind"] == kind and "boots" in row]
        if len(found) != 1 or not found[0]["answered"] or found[0]["last"] is None:
            yield f"{kind}: nothing was heard of it"
            continue
        row, = found
        if len(row["boots"]) != 1:
            yield f"{kind}: it was started {len(row['boots'])} times"
        if row["out_of_order"]:
            yield f"{kind}: {row['out_of_order']} numbers out of order"
        if not earliest <= row["last"] <= latest:
            yield f"{kind}: the last word of it came at {row['last']:.0f}"
        # A silence is written down when it is over: then the machine had answered before the crash and after it.
        silent = [row["silent_from"] for row in rows if row["kind"] == kind and "silent_from" in row]
        for crash in crashes:
            if not any(abs(at - crash) <= CLOCKS for at in silent):
                yield f"{kind}: there was no silence at the crash at {crash}, or it did not go on after it"


def alive(rows, crashes, ended):
    """The same for a machine that is still there at the end."""
    yield from heard(rows, crashes, ended - 2, float("inf"))
    for row in rows:
        if "boots" in row and row["ended"] is not None:
            yield f"{row['kind']}: the connection ended, {row['ended']}"
        if row["kind"] == "ask" and "boots" in row and row["answered"] != row["asked"]:
            yield f"ask: {row['answered']} answers to {row['asked']} numbers"


def judge(kind, folder):
    """Every reason against it."""
    begun, ended = (int((folder / name).read_text()) for name in ("begun", "ended"))
    ids = {name: (folder / name).read_text().split()[0] for name in MACHINES}
    console = (folder / "console.txt").read_text(errors="replace")
    panics = PANIC.findall(console)
    if panics != [WORDS[kind]] * 3:
        yield f"the server died {len(panics)} times: {panics}"
    if (started := len(re.findall(r"\] Linux version ", console))) != 3:
        yield f"{started} Linuxes started after three crashes"

    crashes = lines(folder / "crashes.jsonl")
    if len(crashes) != 3 or len({crash["boot"] for crash in crashes}) != 3:
        yield f"{len(crashes)} crashes of different Linuxes are written down"
        return
    times = [crash["utc"] for crash in crashes]
    if times[2] - times[0] > WITHIN:
        yield f"the three crashes took {times[2] - times[0]} s, and only those of {WITHIN} s count"
    if times != sorted(times) or not all(begun - CLOCKS <= at <= ended for at in times):
        yield f"a crash at {min(times)}, and the run is from {begun} to {ended}"
    to_blame = ids["asks"] if kind == "machine" else None
    if any(crash["machine"] != to_blame for crash in crashes):
        yield f"to blame are {[crash['machine'] for crash in crashes]}, and not {to_blame}"
    if WORDS[kind] not in (folder / "status.txt").read_text():
        yield "raise status does not say what the last crash was"

    down = ["asks"] if kind == "machine" else []
    for name in MACHINES:
        said = json.loads((folder / f"{name}.json").read_text())
        rows = lines(folder / f"heard-{name}.jsonl")
        waiting = said.get("waiting") or ""
        if name in down:
            if "crashed 3 times" not in waiting or "stays down" not in waiting:
                yield f"{name}: vx says no such reason, but {waiting!r}"
            # It ran before the first crash and went on after the first two, and the third one was the end of it.
            yield from (f"{name}: {why}" for why in heard(rows, times[:2], times[2] - CLOCKS, times[2] + CLOCKS))
        else:
            if said.get("phase") != "running" or waiting:
                yield f"{name}: vx says {said.get('phase')}, {waiting!r}"
            yield from (f"{name}: {why}" for why in alive(rows, times, ended))


def main():
    if len(sys.argv) != 3 or sys.argv[1] not in WORDS:
        sys.exit(__doc__)
    try:
        reasons = list(judge(sys.argv[1], Path(sys.argv[2])))
    except (OSError, ValueError, KeyError, TypeError) as error:
        reasons = [f"it cannot be judged: {type(error).__name__}: {error}"]
    print("\n".join(f"WRONG: {why}" for why in reasons) or "as it has to be")
    sys.exit(bool(reasons))


if __name__ == "__main__":
    main()
