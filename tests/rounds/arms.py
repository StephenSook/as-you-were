#!/usr/bin/env python3
"""What a crash of the server takes from a machine on it, with virtax alone and with As You Were, side by side. Each word is
counted from the raw files of rounds: by plain.py, or by the two judges whose words again.py writes down.

arms.py show <folder>...     these rounds, all with one release of virtax. When none of them is with virtax alone, the recorded
                             ones in results/ stand beside them, and it says so
arms.py readme [--check]     all recorded ones in results/, written between the two marks in README.md: a table of those with the
                             release that tests/qemu/virtax.txt names, and a line for each earlier one. The crashes in results/vx
                             are the column with As You Were. With --check it only says whether that is what stands there
arms.py check [<folder>...]  counts them again from their raw files, without a folder all that make the table
"""
import json
import pathlib
import re
import shutil
import subprocess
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


KINDS = {"qemu": "a virtual server", "metal": "a real server"}


def judged(root, release):
    """What both judges say of the counted crashes with our build, for each kind of server: its build, how many there were, after how
    many the machine went on, and the longest silence of each of those in seconds. again.py writes that down, tests/facts.py
    holds it against the raw files, and nothing else is believed: a crash after which the machine did not go on counts as one."""
    said = [json.loads(line[5:]) for line in (root / "again.txt").read_text(encoding="utf-8").splitlines() if line.startswith("FACT ")]
    facts, made = {x["id"]: x for x in said}, {}
    for path in sorted(root.glob("*/judged/*-panic/meta.json")):
        meta, name = json.loads(path.read_text(encoding="utf-8")), path.parts[-4]
        build = (meta["virtax"].split(",")[0], meta["provenance"].get("build") or "", meta["provenance"]["commit"])
        made.setdefault(meta["rig"], {}).setdefault(build, []).extend([name, f"{name}.{path.parts[-2].split('-')[0]}"])
    found = {}
    for rig, builds in made.items():
        if len(builds) != 1:
            sys.exit(f"{root} has crashes of {KINDS[rig]} with {len(builds)} builds, and one column is for one: {', '.join(sorted(b[0] for b in builds))}")
        ((version, build, commit), names), = builds.items()
        if not version.startswith(f"vx {release}+ayw."):
            sys.exit(f"{root} has crashes with {version}, and the table is for v{release}")
        count = facts.get(f"{root.name}-went-on-{rig}-{build[:8]}-{commit[:8]}")
        silent = sorted(facts[x]["value"] / 1000 for x in (f"{root.name}-silence-{name}" for name in names) if x in facts)
        if not count or len(silent) != count["value"]:
            sys.exit(f"{root}/again.txt does not have what these crashes show: python3 tests/rounds/again.py {root}")
        found[rig] = {"build": version.split("+ayw.")[1], "crashes": count["n"], "went_on": count["value"], "silent": silent}
    return found


def of_judged(x):
    """One column of the table. Both judges say PASS only if the connections, the machine and its memory are the same as before."""
    whole = x["went_on"] == x["crashes"]
    return [f"{word}{'' if whole else ' in {went_on} of {crashes}'.format(**x)}" for word in ("kept", "goes on", "kept")] + [
        span(x["silent"] + ([] if whole else [None]), "no end counted"), "-", str(x["crashes"])]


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


def table(alone, ours, release, of="", judges=None):
    """Markdown that a terminal shows well, too."""
    names = [name for name, _ in ROWS] + ["Longest silence on the open connection, in seconds", "Seconds until it answers a new connection", "Rounds counted"]
    right = [("with As You Were", column(ours))] if ours or not judges else []
    for rig, x in (judges or {}).items():
        right.append((f"with As You Were, build {x['build']}{', on a real server' if rig == 'metal' else ''}", of_judged(x)))
    lines = [["When the server's Linux crashes", f"with virtax v{release} alone{of}", *(title for title, _ in right)],
             *zip(names, column(alone, "not recorded yet"), *(cells for _, cells in right))]
    wide = [max(len(line[i]) for line in lines) for i in range(len(lines[0]))]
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
    judges = judged(results / "vx", release) if (results / "vx").exists() else None
    said = [table(rounds.pop(release, []), counted(sorted(results.glob("ours-*"))), release, judges=judges), *(earlier(*x) for x in rounds.items())]
    wanted = "\n\n".join([before + MARKS[0], *said, MARKS[1] + after])
    if check and wanted != text:
        sys.exit(f"{path.name} says something else than the raw files: python3 tests/rounds/arms.py readme")
    if not check:
        path.write_bytes(wanted.encode())


def check(folders, results=ROOT / "results"):
    """Counts these rounds again. The crashes that two judges decide need more than Python alone, and where that is missing it says
    that they were not counted."""
    release = re.search(r"(?m)^version (\S+)$", (ROOT / "tests/qemu/virtax.txt").read_text())[1]
    folders = list(map(pathlib.Path, folders)) or sorted(x for kind in ("plain-*", "try-*", "ours-*", "vx") for x in results.glob(kind))
    # One round of such a folder is asked about together with the others: they are counted as one.
    kept = {(x if (x / "again.txt").exists() else x.parent).resolve() for x in folders if (x / "again.txt").exists() or (x / "judged").is_dir()}
    rest = [x for x in folders if not {x.resolve(), x.resolve().parent} & kept]
    worst = plain.check(rest) if rest else 0
    for root in sorted(kept):
        why = "their judges run on Linux" if sys.platform != "linux" else "Python 3.12 is needed" if sys.version_info < (3, 12) else \
            "one of their judges is written in Go, and go is not here" if not shutil.which("go") else None
        if not why:
            # again.txt names the folder as it is called from the root of the repository.
            run = subprocess.run([sys.executable, "-B", ROOT / "tests/rounds/again.py", f"{root.parent.name}/{root.name}", "--check"],
                                 cwd=root.parent.parent, capture_output=True, text=True)
            if run.returncode:
                print(run.stderr.strip())
                worst = max(worst, 1)
                continue
        for rig, x in judged(root, release).items():
            print(f"{x['crashes']} crashes of {KINDS[rig]} with our build {x['build']}, asked about by run.py: the machine went on after {x['went_on']}, "
                  f"silent for {span(x['silent'], '')} s\n  {root.name}: "
                  + (f"not counted again here, {why}. This is what again.txt says" if why else "both judges were asked again and say so"))
            worst = max(worst, x["went_on"] != x["crashes"])
    return worst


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
    elif sys.argv[1:2] == ["check"]:
        sys.exit(check(sys.argv[2:]))
    else:
        sys.exit(__doc__)
