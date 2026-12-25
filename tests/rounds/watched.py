"""How long the connections from before a crash were asked after the machine was back, for the rounds of README.md.

watched.py            writes results/watched.txt, with a FACT line for each folder
watched.py --check    fails when that file differs from what the raw files say

A round says "kept" when the old connections answered until its caller had asked all that it wanted. Whether they would
have answered an hour later, it does not say. So this counts from the first answer after the silence to the last one.
It takes the rounds after which the machine went on, and how long each was silent, from the folder's again.txt.
"""
import json
from pathlib import Path
import re
import sys

FOLDERS = ("rented-1", "rented-2", "vx")
TARGET = Path("results/watched.txt")


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def watched(folder, silence):
    """Milliseconds from the end of the silence of the crash to the last answer of the round."""
    crash, = [e["t_ms"] for e in rows(folder / "events.jsonl") if e["step"] == "panic"]
    times = sorted(a["t_ms"] for a in rows(folder / "guest.jsonl"))
    back, = [t for before, t in zip(times, times[1:]) if t - before == silence and t > crash]
    return times[-1] - back


def rounds(root):
    """The rounds of this folder that went on: name, silence in ms and commit, as again.txt has them."""
    facts = [json.loads(line[5:]) for line in (root / "again.txt").read_text(encoding="utf-8").splitlines()
             if line.startswith("FACT ")]
    name = re.compile(re.escape(root.name) + "-silence-(.+)")
    return [(m[1], fact["value"], fact["commit"]) for fact in facts for m in [name.fullmatch(fact["id"])] if m]


def told(root):
    lines, facts = [], []
    for name in FOLDERS:
        found, made = {}, set()
        for label, silence, commit in rounds(root / name):
            folder, = (root / name / label / "judged").glob("*-panic")
            found[label] = watched(folder, silence) / 1000
            made.add(commit)
        commit, = made
        lines += [f"{name:<9} {label:<6} {seconds:.1f}" for label, seconds in found.items()]
        facts.append("FACT " + json.dumps({
            "id": f"watched-{name}-s", "value": round(max(found.values()), 1), "unit": "seconds from the first answer "
            "after the crash to the last one that was asked for; the longest round, and as worst the shortest",
            "n": len(found), "worst": round(min(found.values()), 1), "commit": commit,
            "run": "python3 tests/rounds/watched.py"}))
    return "\n".join(["How long the old connections were asked after the machine was back: python3 tests/rounds/watched.py",
                      "", "folder    round  seconds", *lines, "", *facts]) + "\n"


if __name__ == "__main__":
    text = told(Path("results"))
    if sys.argv[1:] == ["--check"]:
        if not TARGET.exists() or TARGET.read_text(encoding="utf-8") != text:
            sys.exit(f"{TARGET} is not what the raw files say: python3 tests/rounds/watched.py")
    elif sys.argv[1:]:
        sys.exit(__doc__)
    else:
        TARGET.write_text(text, encoding="utf-8", newline="\n")
