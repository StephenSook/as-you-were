#!/usr/bin/env python3
"""How long a connection from before the crash waited at the longest, for a series on a real server.

longest_wait.py <folder of a series, such as results/rented-3>   a line for each round, and FACT lines

Two connections of each round are open when the server's Linux crashes. One is the caller's of the judged machine: its wait
is the one that the judges found (judged/rounds.jsonl). The other goes to a third machine that no judge looks at, and it is
asked ten times a second until ten minutes after the crash (old-connection/rows.jsonl): its wait is the longest time from one
answer to the next. Beside those questions the file has other lines, of new connections. A round in which the old connection
ended early is an error here, because then its longest wait says nothing.
"""
import json
from pathlib import Path
import sys


class Broken(Exception):
    pass


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def look(folder):
    verdict, = (row for row in rows(folder / "judged/rounds.jsonl") if row["case"] == "panic")
    if verdict["verdict"] != "PASS":
        raise Broken(f"{folder.name}: the judged machine did not go on")
    asked = rows(folder / "old-connection/rows.jsonl")
    answers, end = [row for row in asked if row[0] == "old"], asked[-1]
    if end[0] != "end" or not answers or [row[2] for row in answers] != list(range(1, end[2] + 1)):
        raise Broken(f"{folder.name}: the third machine was not asked over one connection to the end")
    came = [when + took / 1000 for _, _, _, when, took, *_ in answers]
    return verdict["silence_ms"], round(max(b - a for a, b in zip(came, came[1:])) * 1000)


def main(series):
    found = {folder.name: look(folder) for folder in sorted(series.iterdir()) if (folder / "old-connection").is_dir()}
    if not found:
        raise Broken(f"{series}: no round with an old connection")
    metas = [path for name in found for path in (series / name / "judged").glob("*-panic/meta.json")]
    build, = {json.loads(path.read_text(encoding="utf-8"))["provenance"]["build"] for path in metas}
    print("The longest wait of a connection that was open when the server's Linux crashed, ms\n")
    print(f"{'round':<8}{'the judged machine':>20}{'the third machine':>20}")
    for name, waits in found.items():
        print(f"{name:<8}" + "".join(f"{ms:>20,}" for ms in waits))
    print()
    run = f"python3 tests/rounds/longest_wait.py results/{series.name}"
    for name, (_, waited) in found.items():
        print("FACT " + json.dumps({"id": f"{series.name}-old-wait-{name}", "value": waited, "n": 1, "worst": None, "commit": build, "run": run,
                                    "unit": "ms that the caller of a third machine, over one old connection, heard nothing"}))
    whose = {"judged": "the caller of the judged machine", "third": "the caller of a third machine, over one old connection,"}
    for name, waits in zip(whose, zip(*found.values())):
        print("FACT " + json.dumps({
            "id": f"{series.name}-longest-wait-{name}", "value": max(waits), "n": len(waits), "worst": min(waits),
            "unit": f"ms that {whose[name]} heard nothing, the longest of the rounds, worst: the shortest",
            "commit": build, "run": run}))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        main(Path(sys.argv[1]).resolve())
    except (Broken, OSError, ValueError, KeyError) as error:
        sys.exit(f"longest_wait.py: {type(error).__name__}: {error}")
