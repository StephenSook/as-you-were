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


def lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def alive(rows, begun, ended):
    """Why this machine did not go on as it was, on both connections and through each of the three crashes."""
    for kind in ("tell", "ask"):
        found = [row for row in rows if row["kind"] == kind and "boots" in row]
        if len(found) != 1:
            yield f"{kind}: nothing was counted"
            continue
        row, = found
        silent = [row for row in rows if row["kind"] == kind and row.get("silent_from", 0) >= begun]
        if row["ended"] is not None or row["last"] is None or row["last"] < ended - 2:
            yield f"{kind}: the connection ended, {row['ended']}"
        if len(row["boots"]) != 1:
            yield f"{kind}: it was started {len(row['boots'])} times"
        if row["out_of_order"]:
            yield f"{kind}: {row['out_of_order']} numbers out of order"
        if kind == "ask" and row["answered"] != row["asked"]:
            yield f"ask: {row['answered']} answers to {row['asked']} numbers"
        if len(silent) < 3:
            yield f"{kind}: {len(silent)} silences in three crashes"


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
    to_blame = ids["asks"] if kind == "machine" else None
    if any(crash["machine"] != to_blame for crash in crashes):
        yield f"to blame are {[crash['machine'] for crash in crashes]}, and not {to_blame}"
    if WORDS[kind] not in (folder / "status.txt").read_text():
        yield "raise status does not say what the last crash was"

    down = ["asks"] if kind == "machine" else []
    for name in MACHINES:
        said = json.loads((folder / f"{name}.json").read_text())
        heard = lines(folder / f"heard-{name}.jsonl")
        waiting = said.get("waiting") or ""
        if name in down:
            if "crashed 3 times" not in waiting or "stays down" not in waiting:
                yield f"{name}: vx says no such reason, but {waiting!r}"
            last = [row["last"] for row in heard if "boots" in row]
            if len(last) != 2 or max(at or 0 for at in last) > ended - 60:
                yield f"{name}: it still answers"
        else:
            if said.get("phase") != "running" or waiting:
                yield f"{name}: vx says {said.get('phase')}, {waiting!r}"
            yield from (f"{name}: {why}" for why in alive(heard, begun, ended))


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
