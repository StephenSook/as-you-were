#!/usr/bin/env python3
"""What a crash of the server takes from a machine on it, with virtax alone and with As You Were, side by side. Each word is
counted from the raw files of rounds, by plain.py.

arms.py show <folder>...     these rounds, all with one release of virtax. When none of them is with virtax alone, the recorded
                             ones in results/ stand beside them, and it says so
arms.py readme [--check]     all recorded ones in results/, written between the two marks in README.md: a table of those with the
                             release that tests/qemu/virtax.txt names, and a line for each earlier one. With --check it only
                             says whether that is what stands there
"""
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
import plain  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent.parent
MARKS = "<!-- made by tests/rounds/arms.py readme -->", "<!-- end of what arms.py made -->"
# The second column without a round: our build is there to be loaded, or it is not.
NOT_YET = "not run here" if (ROOT / "tests/qemu/release.txt").exists() else "not in this release yet"
ROWS = [
    ("The open connection is", lambda x: x["connection"]),
    ("The machine", lambda x: {"different": "starts anew", "same": "goes on", "none": "does not answer"}[x["boot"]]),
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


def span(seconds, never):
    """From the shortest to the longest, and one that had no end is not left out."""
    there = sorted(x for x in seconds if x is not None)
    said = [f"{there[0]:.1f}" + (f" to {there[-1]:.1f}" if len(there) > 1 else "")] if there else []
    return ", ".join(said + ([never] if None in seconds else []))


def column(rounds, without=NOT_YET):
    if not rounds:
        return [without] * (len(ROWS) + 3)
    return [", ".join(sorted({of(x) for x in rounds})) for _, of in ROWS] + [
        span([x.get("pause") if x["connection"] == "kept" else None for x in rounds], "for good"),
        span([x["seconds"] for x in rounds], "never"), str(len(rounds))]


def halves(rounds):
    return [x for x in rounds if not x["ours"]], [x for x in rounds if x["ours"]]


def releases(rounds):
    """The rounds of each release of virtax by themselves, the newest first."""
    found = {}
    for x in rounds:
        found.setdefault(x["virtax"], []).append(x)
    return dict(sorted(found.items(), key=lambda pair: [int(n) for n in pair[0].split(".")], reverse=True))


def earlier(release, rounds):
    is_, machine, value, _, seconds, count = column(rounds)
    return (f"With virtax v{release}, which came before and is not counted above: connection {is_}, machine {machine}, value {value}; "
            f"seconds until it answers a new connection: {seconds}; rounds counted: {count}.")


def recorded(kind):
    return counted(sorted(x for name in kind for x in (ROOT / "results").glob(name)))


def table(alone, ours, release, of=""):
    """Markdown that a terminal shows well, too."""
    names = [name for name, _ in ROWS] + ["Longest silence on the open connection, in seconds", "Seconds until it answers a new connection", "Rounds counted"]
    lines = [["When the server's Linux crashes", f"with virtax v{release} alone{of}", "with As You Were"], *zip(names, column(alone, "not recorded yet"), column(ours))]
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
    release = re.search(r"(?m)^version (\S+)$", (ROOT / "tests/qemu/virtax.txt").read_text())[1]
    rounds = releases(alone)
    said = [table(rounds.pop(release, []), counted(sorted(results.glob("ours-*"))), release), *(earlier(*x) for x in rounds.items())]
    wanted = "\n\n".join([before + MARKS[0], *said, MARKS[1] + after])
    if check and wanted != text:
        sys.exit(f"{path.name} says something else than the raw files: python3 tests/rounds/arms.py readme")
    if not check:
        path.write_bytes(wanted.encode())


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "show":
        alone, ours = halves(counted(sys.argv[2:]))
        found = list(releases(alone + [x for x in ours if x["virtax"]]))
        if len(found) != 1:
            sys.exit(f"these rounds have a crash with {len(found)} releases of virtax, and one table is for one: {', '.join(found)}")
        before = [] if alone else releases(recorded(["plain-*", "try-*"])).get(found[0], [])
        print(table(alone or before, ours, found[0], ", recorded" if before else ""))
        if before:
            print("\nRecorded: not a round of this computer. Its raw files are in results/, and ./try plain makes a new one here.")
    elif sys.argv[1:] in (["readme"], ["readme", "--check"]):
        readme(len(sys.argv) == 3)
    else:
        sys.exit(__doc__)
