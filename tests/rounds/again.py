"""Ask both judges again about every kept crash of a folder, and write down what they say.

again.py results/vx            writes results/vx/again.txt, with a FACT line for each number that a text may name
again.py results/vx --check    fails when that file differs from what the raw files say

A crash that was set aside as results/superseded/vx-... is asked about too. Without those the count would only have what
went well. One whose files are of an older form is named, but no number is made from it: the judges cannot decide it. So is
one that broke off, which left no meta.json.
"""
import json
from pathlib import Path
import sys
import tempfile

if __package__:
    from . import record
    from .judge import SCHEMA
else:
    import record
    from judge import SCHEMA

# The server's own system starts the storage server anew four to six seconds after the crash. Only a caller that asked
# for work until then can say how long that took.
UNTIL = 6000


def waits(folder, silence):
    """How long each request for work took that was sent after the machine was back: (sent after the crash, took) in ms."""
    crash, = [e["t_ms"] for e in record.rows(folder / "events.jsonl") if e["step"] == "panic"]
    answers = {a["count"]: a["t_ms"] for a in record.rows(folder / "guest.jsonl")}
    times = sorted(answers.values())
    # An answer that was on its way in the crash can come after it, so the machine is back at the end of the silence.
    back, = [t for before, t in zip(times, times[1:]) if t - before == silence and t > crash]
    asked = [(q["t_ms"], answers[q["count"]]) for q in record.rows(folder / "caller.jsonl")
             if q["op"] == "work" and q["count"] in answers]
    return [(sent - crash, t - sent) for sent, t in asked if sent >= back]


def crashes(root):
    """The name of each round, with a star when it was set aside, and the folder of its crash."""
    here = {folder.relative_to(root).parts[0]: folder for folder in root.glob("*/judged/*-panic")}
    aside, before = root.parent / "superseded", f"{root.name}-"
    there = {folder.relative_to(aside).parts[0].removeprefix(before) + "*": folder
             for folder in aside.glob(f"{before}*/judged/*-panic")}
    return sorted((here | there).items())


def again(root, checker):
    folders = crashes(root)
    if not folders:
        raise ValueError(f"no crash is kept in {root}")
    run = f"python3 tests/rounds/again.py {root.as_posix()}"
    lines = [f"What both judges say of these crashes today: {run}", "",
             "round  judge.py    recheck.go  confirmed  on the disk  silence_ms  longest wait after it_ms  reasons"]
    facts, went_on, counted, older, broken, commits = [], 0, 0, [], [], set()

    def fact(name, value, unit, n, commit):
        facts.append("FACT " + json.dumps(dict(id=f"{root.name}-{name}", value=value, unit=unit, n=n, worst=None,
                                               commit=commit, run=run)))

    for name, folder in folders:
        if not (folder / "meta.json").exists():
            broken.append(name.rstrip("*"))
            lines.append(f"{name:<6} {'-':<11} {'-':<11} {'-':<10} {'-':<12} {'-':<11} {'-':<25} broke_off")
            continue
        python, other = record.ask(folder, checker)
        if python != other:
            raise ValueError(f"the judges do not agree about {folder}")
        meta, = record.rows(folder / "meta.json")
        commit = meta["provenance"]["commit"]
        # Only when nothing else is wrong. A round of an older form that shows a failure is a failure.
        if python["reasons"] == [f"recorded_before_form_{SCHEMA}"]:
            older.append(name.rstrip("*"))
        else:
            counted += 1
            commits.add(commit)
        passed = python["verdict"] == "PASS"
        went_on += passed
        silence = python["silence_ms"] if passed else None
        later = waits(folder, silence) if passed else []
        longest = max(took for _, took in later) if later and later[-1][0] >= UNTIL else None
        cells = [f"{'-' if x is None else x}" for x in (python["confirmed"], python["on_disk"], silence, longest)]
        lines.append(f"{name:<6} {python['verdict']:<11} {other['verdict']:<11} {cells[0]:<10} {cells[1]:<12} "
                     f"{cells[2]:<11} {cells[3]:<25} {' '.join(python['reasons'])}")
        if passed:
            fact(f"silence-{name}", silence, "ms without an answer", 1, commit)
            if longest is not None:
                fact(f"later-{name}", longest, "ms, the longest wait for work after the comeback", 1, commit)
    if any(name.endswith("*") for name, _ in folders):
        lines.append("* was set aside: results/superseded/README.md")
    if older:
        lines.append(f"Not counted, because the judges ask for more than their files have: {', '.join(older)}")
    if broken:
        lines.append(f"Broke off, so the judges have no word on it: {', '.join(broken)}")
    if counted:
        fact("went-on", went_on, "crashes after which the machine went on, as both judges say", counted,
             " ".join(sorted(commits)))
    return "\n".join([*lines, *([""] if facts else []), *facts]) + "\n"


def main(root, check):
    with tempfile.TemporaryDirectory() as d:
        text = again(root, record.build(Path(d) / "recheck"))
    target = root / "again.txt"
    if not check:
        target.write_text(text, encoding="utf-8", newline="\n")
    elif not target.is_file() or target.read_text(encoding="utf-8") != text:
        sys.exit(f"{target} differs from what the raw files say: python3 tests/rounds/again.py {root.as_posix()}")
    print(text, end="")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3) or sys.argv[2:] not in ([], ["--check"]):
        sys.exit(__doc__)
    main(Path(sys.argv[1]), bool(sys.argv[2:]))
