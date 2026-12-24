#!/usr/bin/env python3
"""What a crash of the server takes from a machine on it, with virtax alone and with As You Were, side by side. Each word is
counted from the raw files of rounds, by plain.py.

arms.py show <folder>...     these rounds with virtax alone
arms.py readme [--check]     all recorded ones in results/, written between the two marks in README.md; with --check it only
                             says whether that is what stands there
"""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
import plain  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
MARKS = "<!-- made by tests/rounds/arms.py readme -->", "<!-- end of what arms.py made -->"
NOT_YET = "not in this release yet"
ROWS = [
    ("The open connection is", lambda x: x["connection"]),
    ("The machine", lambda x: {"different": "starts anew", "same": "goes on"}[x["boot"]]),
    ("A value that was only in its memory is", lambda x: x["value"]),
]


def counted(folders):
    """What these rounds showed. A round that shows nothing is not left out without a word."""
    seen, found = {}, []
    for folder in map(pathlib.Path, folders):
        code, _, said, shown = plain.judge(folder.resolve(), seen)
        if code not in (0, 1):
            sys.exit(said)
        if shown["planted"]:
            found.append(shown)
    return found


def column(rounds):
    if not rounds:
        return [NOT_YET] * (len(ROWS) + 2)
    seconds = sorted(x["seconds"] for x in rounds)
    return [", ".join(sorted({of(x) for x in rounds})) for _, of in ROWS] + [
        f"{seconds[0]:.1f}" + (f" to {seconds[-1]:.1f}" if len(seconds) > 1 else ""), str(len(rounds))]


def table(alone, ours):
    """Markdown that a terminal shows well, too."""
    names = [name for name, _ in ROWS] + ["Seconds until it answers a new connection", "Rounds counted"]
    lines = [["When the server's Linux crashes", "with virtax alone", "with As You Were"], *zip(names, column(alone), column(ours))]
    wide = [max(len(line[i]) for line in lines) for i in range(3)]
    text = ["| " + " | ".join(cell.ljust(w) for cell, w in zip(line, wide)) + " |" for line in lines]
    return "\n".join([text[0], "|" + "|".join("-" * (w + 2) for w in wide) + "|", *text[1:]])


def readme(check, path=ROOT / "README.md", results=ROOT / "results"):
    alone = counted(sorted([*results.glob("plain-*"), *results.glob("try-*")]))
    if not alone:
        sys.exit("no recorded round was found, so there is nothing to say")
    text = path.read_text(encoding="utf-8")
    if [text.count(mark) for mark in MARKS] != [1, 1]:
        sys.exit(f"{path.name} does not have the two marks once each")
    before, rest = text.split(MARKS[0])
    after = rest.split(MARKS[1])[1]
    wanted = f"{before}{MARKS[0]}\n\n{table(alone, counted(sorted(results.glob('ours-*'))))}\n\n{MARKS[1]}{after}"
    if check and wanted != text:
        sys.exit(f"{path.name} says something else than the raw files: python3 tests/rounds/arms.py readme")
    if not check:
        path.write_bytes(wanted.encode())


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "show":
        print(table(counted(sys.argv[2:]), []))
    elif sys.argv[1:] in (["readme"], ["readme", "--check"]):
        readme(len(sys.argv) == 3)
    else:
        sys.exit(__doc__)
