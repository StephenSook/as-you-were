#!/usr/bin/env python3
"""How long the caller from before a crash was answered after it, in rounds of ./try with our build.

how_long.py <seconds> <folder>...   a line for each round: its folder, its processor, what ./try check says of it, when that caller
                       got its last answer, and its longest wait for one, both in seconds. The crash itself is one of these
                       waits, and so is the time from the last answer to the end. The last line counts the rounds after
                       which the machine went on and that caller was answered until so many seconds after the crash

The judge is plain.py, and nothing here changes what it says. But it also calls a round CARRIED ON whose caller got no answer for
minutes and then one again. Here such a round is not among those that went on: SILENCE of plain.py is the bound.

Exit code: 0 all of them went on for so long, 1 one of them did not, 2 or 3 one of them shows nothing.
"""
import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
import plain  # noqa: E402


def answers(folder):
    """When the last answer came and the longest wait for one, in seconds after the crash. None without a crash or an answer after it."""
    meta = json.loads((folder / "meta.json").read_text())
    if not meta.get("planted"):
        return None
    said, crash = plain.lines(folder / "caller.jsonl"), meta["crash_ns"]
    times = [x["ns"] for x in said if "answer" in x and x["ns"] >= crash]
    if not times:
        return None
    return (times[-1] - crash) / 1e9, max(b - a for a, b in zip([crash, *times], [*times, said[-1]["ns"]])) / 1e9


def look(folder, seconds, seen):
    """Its exit code, and its line."""
    try:
        code, _, said, _ = plain.judge(folder, seen)
        meta, found = json.loads((folder / "meta.json").read_text()), answers(folder)
    except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
        return 2, f"{folder.name} | - | it cannot be read: {type(error).__name__} | - | -"
    last, longest = found or (0, 0)
    if not code and not (meta.get("ours") and found):
        code = 2  # virtax alone, or nothing was planted
    if not code and (last < seconds or longest >= plain.SILENCE / 1e9):
        code = 1
    times = f"{last:.1f} | {longest:.1f}" if found else "- | -"
    return code, f"{folder.name} | {meta.get('processor', '-')} | {said.splitlines()[0]} | {times}"


def main(seconds, folders):
    seen, codes = {}, []
    print("round | processor | what ./try check says | last answer to the first caller, s after the crash | its longest wait, s")
    for folder in folders:
        code, line = look(pathlib.Path(folder).resolve(), seconds, seen)
        codes.append(code)
        print(line)
    print(f"{codes.count(0)} of {len(codes)} went on, and their first caller was answered until {seconds} s after the crash or longer; "
          f"{codes.count(1)} did not, and {len(codes) - codes.count(0) - codes.count(1)} show nothing")
    return max(codes)


if __name__ == "__main__":
    if len(sys.argv) < 3 or not sys.argv[1].isdecimal():
        print(__doc__, file=sys.stderr)
        sys.exit(2)
    sys.exit(main(int(sys.argv[1]), sys.argv[2:]))
