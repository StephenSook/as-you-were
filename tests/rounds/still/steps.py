#!/usr/bin/env python3
"""Whether each crash in the middle of `raise grow` ended as it has to. Usage: steps.py <folder of a run> [<step>...]"""

import json
import re
import sys
from pathlib import Path

LINE = re.compile(r"(\S+): planted (\d+), said before: (yes|no|), then: (back|restarted), has to be: (?:back|restarted)")
# How each step has to end is in the list, not in what the run says.
LIST = [line.split() for line in Path(__file__).with_name("steps.txt").read_text().splitlines()]
ENDS = {words[0]: words[-1] for words in LIST if words and words[0][0] != "#"}


def wrong(step, ends, found, folder):
    """Why this step is not right, or None. `found` is what the run says of it."""
    if not found:
        return "it was not run"
    planted, said, after = found
    if planted != "1":
        return "not one planted crash"
    if not said:
        return "nobody knows what it said before"
    if after == "restarted" and said == "yes":
        return "it said that it was protected, and it was not"
    if after != ends:
        return "it ended in another way"
    if step != "end" and said == "yes":
        return "it said that it was protected before all was done"
    if step == "end" and said != "yes":
        return "it did not say that it was protected, and all was done"
    wakes = [json.loads(line) for line in (folder / f"{step}.wake.jsonl").read_text().splitlines()]
    if ends == "restarted":
        return "a second Linux woke where none was loaded" if wakes else None
    if len(wakes) != 1:
        return f"{len(wakes)} records of the Linux that woke"
    if not wakes[0]["went_on"] or wakes[0]["reasons"]:
        return f"the Linux that woke did not go on: {wakes[0]['reasons']}"
    return None


def main():
    if len(sys.argv) < 2 or not set(sys.argv[2:]) <= set(ENDS):
        sys.exit(__doc__)
    folder, names = Path(sys.argv[1]), sys.argv[2:] or list(ENDS)
    seen, bad = {}, 0
    for line in (folder / "steps.txt").read_text().splitlines():
        found = LINE.fullmatch(line)
        if not found or found[1] in seen or found[1] not in ENDS:
            print(f"cannot be read, or is there twice: {line}")
            bad += 1
        else:
            seen[found[1]] = found.groups()[1:]
    for step in names:
        try:
            why = wrong(step, ENDS[step], seen.get(step), folder)
        except (OSError, ValueError, KeyError) as error:
            why = f"its record cannot be read: {error!r}"
        bad += why is not None
        print(f"{step}: {'as it has to be' if why is None else f'WRONG, {why}'}: {seen.get(step)}")
    print(f"{len(names) - bad} as it has to be, {bad} wrong")
    sys.exit(bad > 0)


if __name__ == "__main__":
    main()
