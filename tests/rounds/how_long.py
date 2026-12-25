#!/usr/bin/env python3
"""How long the caller from before a crash was answered after it, in rounds of ./try with our build.

how_long.py <seconds> <folder>...   a line for each round: its folder, its processor, what ./try check says of it, when that caller
                       got its last answer, and its longest wait for one, both in seconds. The crash itself is one of these
                       waits, and so is the time from the last answer to the end. Then for how long the machine had given
                       answers before the crash, which counts for nothing here. The folder of a computer of the workflow,
                       try-<number>, is named too. After the lines the rounds are counted, all of them and by processor:

    went on                    ./try check says CARRIED ON, and that caller was answered until so many seconds after the crash
    lost                       a crash was planted, and the round is no such one
    silent without a crash     the machine fell silent before a crash was ordered
    no verdict                 ./try check has none, or that caller was told to stop too early while it still got its answers

The judge is plain.py, and nothing here changes what it says. But it also calls a round CARRIED ON whose caller got no answer for
minutes and then one again. Here such a round is lost: SILENCE of plain.py is the bound.

Exit code: 0 all of them went on, 1 one was lost or fell silent, 2 or 3 one has no verdict. The highest one is given.
"""
import json
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
import plain  # noqa: E402

KINDS = ON, LOST, SILENT, NOTHING = "went on", "lost", "silent without a crash", "no verdict"


def answers(said, start, crash):
    """When the last answer came, the longest wait for one, and how long before the crash the first of all came, in seconds. None
    without an answer after it."""
    times = [x["ns"] for x in said if "answer" in x and x["ns"] >= crash]
    if not times:
        return None
    began = min(x["ns"] for x in start + said if "answer" in x)
    return (times[-1] - crash) / 1e9, max(b - a for a, b in zip([crash, *times], [*times, said[-1]["ns"]])) / 1e9, (crash - began) / 1e9


def look(folder, seconds, seen):
    """Its exit code, what it is counted as, its processor, and its line."""
    name, processor = "/".join(folder.parts[-2:]) if re.fullmatch("try-[0-9]+", folder.parent.name) else folder.name, "-"
    try:
        meta = json.loads((folder / "meta.json").read_text())
        processor = meta.get("processor") or "-"
        code, word, said, _ = plain.judge(folder, seen)
        said, found, old = said.splitlines()[0], None, []
        if meta.get("planted"):
            old = plain.lines(folder / "caller.jsonl")
            found = answers(old, plain.lines(folder / "start.jsonl"), meta["crash_ns"])
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        return 2, NOTHING, processor, f"{name} | {processor} | it cannot be read: {type(error).__name__} | - | - | -"
    if not code and not (meta.get("ours") and found):
        code = 2  # virtax alone, or nothing was planted
    elif not code and found[1] >= plain.SILENCE / 1e9:
        code = 1
    elif not code and found[0] < seconds:
        # It is told to stop by plain.sh, and says "time is over" only when no question of its is open: nothing was lost then,
        # and nobody asked any more. Every other end of a connection is one that was lost.
        code = 2 if old[-1].get("end") == "time is over" and "answer" in old[-2] else 1
        said = f"asked for {found[0]:.1f} s only: {said}" if code == 2 else said
    kind = {0: ON, 1: SILENT if word == plain.UNPLANTED else LOST}.get(code, NOTHING)
    return code, kind, processor, f"{name} | {processor} | {said} | " + (" | ".join(f"{x:.1f}" for x in found) if found else "- | - | -")


def main(seconds, folders):
    seen, rounds = {}, []
    print("round | processor | what ./try check says | last answer to the first caller, s after the crash | its longest wait, s | "
          "how long the machine had answered before the crash, s")
    for folder in folders:
        *what, line = look(pathlib.Path(folder).resolve(), seconds, seen)
        rounds.append(what)
        print(line)
    print(f"\nWent on: the first caller was answered until {seconds} s after the crash or longer")
    for name in (None, *sorted({processor for _, _, processor in rounds})):
        kinds = [kind for _, kind, processor in rounds if name in (None, processor)]
        print(f"{name or 'all'}: rounds {len(kinds)}, judged crashes {kinds.count(ON) + kinds.count(LOST)}: "
              + ", ".join(f"{kind} {kinds.count(kind)}" for kind in KINDS))
    return max(code for code, _, _ in rounds)


if __name__ == "__main__":
    if len(sys.argv) < 3 or not sys.argv[1].isdecimal():
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    sys.exit(main(int(sys.argv[1]), sys.argv[2:]))
