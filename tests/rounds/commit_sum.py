# SPDX-License-Identifier: Apache-2.0
"""Counts the rounds of results/commit, in which the answer to COMMIT crashes the server, from the files of each round alone.

  commit_sum.py <folder>             asks tests/commit/commit_judge.py about each series in it and writes summary.txt there, with
                                     the numbers that a text may name, as tests/facts.py wants them
  commit_sum.py --check <folder>     ends with 1 if summary.txt says something else

Counted are `ours` and `plain` alone. The others were played before them, and lie in `before`. A series is a folder that
commit_loop.py wrote. order.txt says when each one was played and with which tests."""
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "commit")]
import commit_judge  # noqa: E402

COUNTED = {"ours": "our build", "plain": "virtax alone"}
MS = 10**6
BEGAN = re.compile(r"^([\d:]{8}) (\S+): (\d+) rounds of (\w+) with seed (\d+) after (\d+) begin, tests of ([0-9a-f]{40}), .* builds beside it: (\d+)$", re.M)


def played(folder):
    """Each series that order.txt names, in its order: when it began, its seed, the commit of its tests, and how many builds ran."""
    return {name: dict(at=at, rounds=int(rounds), kind=kind, seed=int(seed), tests=tests, builds=int(builds))
            for at, name, rounds, kind, seed, _, tests, builds in BEGAN.findall((folder / "order.txt").read_text())}


def times(folder, rounds):
    """Of each round, in ms: from the answer on the wire to the order, from the order to the kept drive and to the next Linux, and
    from the order to the answer to the first question that was asked after it."""
    for n in range(1, rounds + 1):
        t = json.loads((folder / str(n) / "times.json").read_text())
        lines = [json.loads(line) for line in (folder / str(n) / "clients.jsonl").read_text().splitlines()]
        row, = [line for line in lines if (line["client"], line["what"]) == ("one", "row after")]
        yield dict(ordered=(t["ordered_ns"] - t["answer_ns"]) / MS, kept=(t["kept_ns"] - t["ordered_ns"]) / MS,
                   began=(t["next_ns"] - t["ordered_ns"]) / MS, answered=(row["t_ns"] - t["ordered_ns"]) / MS if "said" in row else None,
                   early=row["sent_ns"] < t["next_ns"])


def summary(folder):
    order, lines, facts = played(folder), [], []
    for path in (*(folder / name for name in COUNTED), *sorted((folder / "before").iterdir())):
        told, found, rows = commit_judge.series(path)
        row, wanted = order[path.name], dict(zip(commit_judge.ASKED, commit_judge.EXPECTED[told["kind"]]))
        if (told["kind"], told["rounds"], told["seed"]) != (row["kind"], row["rounds"], row["seed"]):
            raise ValueError(f"{path}: order.txt says something else of this series")
        good = sum(one == wanted for one in found)
        lines.append(f"{path.name}, {'counted' if path.name in COUNTED else 'NOT counted'}: began at {row['at']} UTC, tests of commit {row['tests']}, "
                     f"{row['builds']} builds beside it")
        lines.append(f"  {told['rounds']} rounds of {told['kind']} were to be played, {len(found)} were, and {good} ended as expected. Rows on the drive at the end: {len(rows)}")
        for name in commit_judge.ASKED:
            lines.append(f"  {name}: yes in {sum(one[name] for one in found)} of {len(found)}, expected {'yes' if wanted[name] else 'no'}")
        for n, one in enumerate(times(path, len(found)), 1):
            lines.append(f"  round {n}: ordered {one['ordered']:.1f} ms after the answer, the drive kept {one['kept']:.1f} ms after the order, the next Linux began after "
                         f"{one['began'] / 1000:.2f} s, " + ("the row was asked for before that, too early to count" if one["early"] else
                         f"the same connection had its row after {one['answered'] / 1000:.2f} s" if one["answered"] else "the connection was gone"))
        lines.append("")
        if path.name not in COUNTED:
            continue
        said, which = list(times(path, len(found))), COUNTED[path.name]

        def fact(name, value, unit, n, worst=None):
            facts.append("FACT " + json.dumps(dict(id=f"commit-{path.name}-{name}", value=value, unit=unit, n=n, worst=worst, commit=row["tests"],
                                                   run=f"python3 tests/commit/commit_judge.py results/commit/{path.name}")))
        fact("as-expected", good, f"rounds of {which} that ended as the plan says", told["rounds"])
        for name in commit_judge.ASKED:
            fact(name.replace(" ", "-"), sum(one[name] for one in found), f"rounds of {which} in which this answer was yes: {name}", len(found))
        fact("order-ms", round(max(one["ordered"] for one in said), 1), "ms from the answer to COMMIT on the wire to the order to crash, the longest", len(said))
        if any(one["answered"] for one in said):
            fact("back-s", round(max(one["answered"] for one in said) / 1000, 2), "seconds from the order to crash until the same connection had its row, the longest", len(said))
    return "\n".join([*lines, *facts]) + "\n"


def main(words):
    check, folder = words[:1] == ["--check"], Path(words[-1])
    text, target = summary(folder), folder / "summary.txt"
    if check:
        if not target.is_file() or target.read_text(encoding="utf-8") != text:
            print(f"{target} says something else than the files: python3 tests/rounds/commit_sum.py {folder}")
            return 1
    else:
        target.write_text(text, encoding="utf-8", newline="\n")
    print(text, end="")
    return 0


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3) or sys.argv[1].startswith("-") and sys.argv[1] != "--check":
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1:]))
