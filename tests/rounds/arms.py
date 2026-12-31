#!/usr/bin/env python3
"""What a crash of the server takes from a machine on it, with virtax alone and with As You Were, side by side. Each word is
counted from the raw files of rounds: by plain.py, or by the two judges whose words again.py writes down.

arms.py show <folder>...     these rounds, all with one release of virtax. When none of them is with virtax alone, the recorded
                             ones in results/ stand beside them, and it says so
arms.py readme [--check]     all recorded ones in results/, written between the two marks in docs/EARLIER-BUILDS.md: a table of those with the
                             release that tests/qemu/virtax.txt names. A line for each earlier release stands between the same
                             marks in docs/NUMBERS.md. The crashes in results/vx
                             are the column with As You Were: those of the build that crashed last, and a line for each build
                             before it. Its row on writes needs a disk, and the rounds of plain.py have none: with virtax alone it
                             is counted from results/witness-checks, by the same two judges (results/facts.json).
                             The row on psql, redis-cli and curl is from results/stock, when those crashes were made with the
                             build of the column. Else there is a line on them below
                             With --check it only says whether that is what stands there
arms.py check [<folder>...]  counts the named rounds again, or the recorded rounds and rented series listed in ./try help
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
# What the second column says without a round. Before our build is published there is no such column, and one line below the table says why.
NOT_YET = "not run here" if (ROOT / "tests/qemu/release.txt").exists() else None
UNPUBLISHED = "As You Were is not in this table: our build is not published yet."
ROWS = [
    ("The open connection is", lambda x: x["connection"]),
    ("The machine", lambda x: {"different": "starts anew", "same": "goes on", "none": "does not answer"}[x["boot"]]),
    ("A value that was only in its memory is", lambda x: x["value"]),
]


def counted(folders, without=None):
    """What these rounds showed. A round that shows nothing is not left out without a word, and one that went wrong without a crash,
    which is in no table, neither: what is said about it is put into `without`."""
    seen, found = {}, []
    for folder in map(pathlib.Path, folders):
        code, _, said, shown = plain.judge(folder.resolve(), seen)
        if code not in (0, 1):
            sys.exit(said)
        if shown["planted"]:
            found.append(shown)
        elif code:
            if without is None:
                sys.exit(said)
            without.append((shown, said.split("\n")[0]))
    return found


def span(seconds, never):
    """From the shortest to the longest, and one that had no end is not left out."""
    there = sorted(x for x in seconds if x is not None)
    said = [f"{there[0]:.1f}" + (f" to {there[-1]:.1f}" if len(there) > 1 else "")] if there else []
    return ", ".join(said + ([never] if None in seconds else []))


def column(rounds, without):
    if not rounds:
        return [without] * (len(ROWS) + 3)
    return [", ".join(sorted({of(x) for x in rounds})) for _, of in ROWS] + [
        span([x.get("pause") if x["connection"] == "kept" else None for x in rounds], "for good"),
        span([x["seconds"] for x in rounds], "never"), str(len(rounds))]


def whole(rounds):
    """Whether each processor of the machine and each queue of its card worked after the crash. Older rounds did not ask that."""
    asked = [x["whole"] for x in rounds if "whole" in x]
    if not asked:
        return "not asked"
    said = [word if asked.count(word) == len(asked) else f"{word} in {asked.count(word)} of {len(asked)}" for word in plain.HALVES if word in asked]
    return (", ".join(said) or "works") + (f", not asked in {len(rounds) - len(asked)}" if len(asked) < len(rounds) else "")


def halves(rounds):
    return [x for x in rounds if not x["ours"]], [x for x in rounds if x["ours"]]


def written(fact):
    return f"{fact['value']:,} of {fact['n']:,}" + (fact["unit"].removeprefix("writes") if fact["unit"].startswith("writes") else "")


KINDS = {"qemu": "a virtual server", "metal": "a real server"}


def judged(root, release):
    """What both judges say of the counted crashes with our builds, for each kind of server and with the build that crashed last in
    front: how many there were, after how many the machine went on, and for each of those the longest silence and the time until
    a new connection had its answer, in seconds. again.py writes that down, tests/facts.py holds it against the raw files, and
    nothing else is believed: a crash after which the machine did not go on counts as one."""
    said = [json.loads(line[5:]) for line in (root / "again.txt").read_text(encoding="utf-8").splitlines() if line.startswith("FACT ")]
    facts, made = {x["id"]: x for x in said}, {}
    for path in sorted(root.glob("*/judged/*-panic/meta.json")):
        meta, name = json.loads(path.read_text(encoding="utf-8")), path.parts[-4]
        ran = meta["provenance"]
        build = (meta["virtax"].split(",")[0], ran.get("build") or "", ran["commit"])
        crashed = made.setdefault(meta["rig"], {}).setdefault(build, {"names": [], "times": [], "images": set()})
        crashed["names"] += [name, f"{name}.{path.parts[-2].split('-')[0]}"]
        crashed["times"].append(ran["date_utc"])
        # The installer puts the image of the second Linux under /usr/lib/raise. Rounds before form 6 do not say where it was.
        crashed["images"].add((ran.get("second") or {}).get("image", "").startswith("/usr/lib/raise/"))
    found = {}
    for rig, builds in made.items():
        for (version, build, commit), crashed in sorted(builds.items(), key=lambda pair: max(pair[1]["times"]), reverse=True):
            if not version.startswith(f"vx {release}+ayw."):
                sys.exit(f"{root} has crashes with {version}, and the table is for v{release}")
            if len(crashed["images"]) != 1:
                sys.exit(f"{root}: in some crashes with {version} the installer had loaded the second Linux and in some our test, and one column is for one of the two")
            count = facts.get(f"{root.name}-went-on-{rig}-{build[:8]}-{commit[:8]}")
            silent, new = (sorted(facts[x]["value"] / 1000 for x in (f"{root.name}-{what}-{name}" for name in crashed["names"]) if x in facts)
                           for what in ("silence", "new"))
            disk = facts.get(f"{root.name}-confirmed-before-on-disk-{rig}-{build[:8]}-{commit[:8]}")
            if not count or len(silent) != count["value"] or len(new) not in (0, len(silent)) or silent and not disk:
                sys.exit(f"{root}/again.txt does not have what these crashes show: python3 tests/rounds/again.py {root}")
            found.setdefault(rig, []).append({"build": version.split("+ayw.")[1], "crashes": count["n"], "went_on": count["value"],
                                              "silent": silent, "new": new, "disk": disk, "installed": crashed["images"] == {True}})
    return found


def of_judged(x):
    """One column of the table. Both judges say PASS only if the connections, the machine and its memory are the same as before."""
    whole = x["went_on"] == x["crashes"]
    lost = [] if whole else [None]
    return [f"{word}{'' if whole else ' in {went_on} of {crashes}'.format(**x)}" for word in ("kept", "goes on", "kept")] + [
        span(x["silent"] + lost, "no end counted"), span(x["new"] + lost, "not counted") if x["new"] else "-", str(x["crashes"])]


def before(rig, x):
    """A build whose crashes came before those in the table. Its crashes are not left out, whatever came of them."""
    new = f"; seconds until it answers a new connection: {span(x['new'], '')}" if x["new"] else ""
    return (f"With my build {x['build']}, which came before and is not counted above: the machine went on after {x['went_on']} of {x['crashes']} "
            f"crashes of {KINDS[rig]}; longest silence on the open connection, in seconds: {span(x['silent'], '') or 'no end counted'}{new}.")


def sessions(root, release):
    """After how many crashes the open sessions of psql, redis-cli and curl went on, with virtax alone and with a build of ours."""
    said = [json.loads(line[5:]) for line in (root / "again.txt").read_text(encoding="utf-8").splitlines() if line.startswith("FACT ")]
    facts = {x["id"]: x for x in said}
    alone, ours = (facts.get(f"{root.name}-went-on-{kind}") for kind in ("plain", "ours"))
    build = re.search(rf"\(vx {re.escape(release)}\+ayw\.([0-9a-f]+)\)$", ours["unit"]) if ours else None
    if not alone or not build or not alone["unit"].endswith(f"(vx {release})"):
        sys.exit(f"{root}/again.txt does not have crashes of virtax v{release} alone and of it with a build of ours: python3 tests/rounds/stock_judge.py {root}")
    return {"alone": alone, "ours": ours, "build": build[1]}


def of_sessions(x):
    return (f"With my build {x['build']} the open sessions of psql, redis-cli and curl went on after {written(x['ours'])} crashes, and with virtax alone "
            f"after {written(x['alone'])}. <!-- fact: {x['alone']['id']}, {x['ours']['id']} -->")


def releases(rounds):
    """The rounds of each release of virtax by themselves, the newest first."""
    found = {}
    for x in rounds:
        found.setdefault(x["virtax"], []).append(x)
    return dict(sorted(found.items(), key=lambda pair: [int(n) for n in pair[0].split(".")], reverse=True))


def earlier(release, rounds):
    is_, machine, value, _, seconds, count = column(rounds, None)
    return (f"With virtax v{release}, which came before and is not counted in that table: connection {is_}, machine {machine}, value {value}; "
            f"seconds until it answers a new connection: {seconds}; rounds counted: {count}.")


def recorded(kind):
    return counted(sorted(x for name in kind for x in (ROOT / "results").glob(name)))


def table(alone, ours, release, of="", judges=None, writes=None, stock=None, none=NOT_YET):
    """Markdown that a terminal shows well, too. `none`: why there is nothing of our build, or None before it is published. `writes`: what virtax alone kept of the writes on a disk, in crashes that were judged.
    `stock`: the sessions of psql, redis-cli and curl, for the column with the same build on virtual servers."""
    names = [name for name, _ in ROWS] + ["Longest silence on the open connection, in seconds", "Seconds until it answers a new connection", "Rounds counted"]
    beside = bool(ours or not judges and none)
    right = [("with As You Were", column(ours, none))] if beside else []
    for rig, (x, *_) in (judges or {}).items():
        right.append((f"with As You Were, build {x['build']}{', on a real server' if rig == 'metal' else ''}", of_judged(x)))
    lines = [["When the server's Linux crashes", f"with virtax v{release} alone{of}", *(title for title, _ in right)],
             *zip(names, column(alone, "not recorded yet"), *(cells for _, cells in right))]
    facts, named = [x["id"] for x in (writes, *(x["disk"] for x, *_ in (judges or {}).values())) if x], {}
    if judges:
        cells = [written(x["disk"]) if x["disk"] else "not read" for x, *_ in judges.values()]
        lines.insert(1 + len(ROWS), ["Writes confirmed before the crash and on the disk after it", written(writes) if writes else "not recorded yet",
                                     *["-"] * (len(right) - len(cells)), *cells])
        named[1 + len(ROWS)] = facts
    if stock:
        lines.insert(len(lines) - 3, ["Crashes after which open sessions of psql, redis-cli and curl went on", written(stock["alone"]),
                                      *["-"] * (len(right) - len(judges)), *(written(stock["ours"]) if rig == "qemu" else "-" for rig in judges)])
        named[len(lines) - 4] = [stock["alone"]["id"], stock["ours"]["id"]]
    if any("whole" in x for x in alone + ours):
        lines.insert(len(lines) - 1, ["Each processor and card queue of the machine afterwards", whole(alone), *([whole(ours) if ours else none] if beside else []),
                                      *["-"] * len(judges or {})])
    wide = [max(len(line[i]) for line in lines) for i in range(len(lines[0]))]
    text = ["| " + " | ".join(cell.ljust(w) for cell, w in zip(line, wide)) + " |" for line in lines]
    for row, facts in named.items():
        if facts:
            text[row] = f"{text[row][:-1]}<!-- fact: {', '.join(facts)} --> |"
    below = [] if right else ["", UNPUBLISHED]
    return "\n".join([text[0], "|" + "|".join("-" * (w + 2) for w in wide) + "|", *text[1:], *below])


def put(check, path, said):
    """Writes these parts between the two marks of a page, or only looks whether they stand there."""
    text = path.read_text(encoding="utf-8")
    if [text.count(mark) for mark in MARKS] != [1, 1]:
        sys.exit(f"{path.name} does not have the two marks once each")
    top, rest = text.split(MARKS[0])
    wanted = "\n\n".join([top + MARKS[0], *said, MARKS[1] + rest.split(MARKS[1])[1]])
    if check and wanted != text:
        sys.exit(f"{path.name} says something else than the raw files: python3 tests/rounds/arms.py readme")
    if not check:
        path.write_bytes(wanted.encode())


def readme(check, path=ROOT / "docs/EARLIER-BUILDS.md", numbers=ROOT / "docs/NUMBERS.md", results=ROOT / "results"):
    alone = counted(sorted([*results.glob("plain-*"), *results.glob("try-*")]))
    if not alone:
        sys.exit("no recorded round was found, so there is nothing to say")
    release = re.search(r"(?m)^version (\S+)$", (ROOT / "tests/qemu/virtax.txt").read_text())[1]
    rounds = releases(alone)
    judges = judged(results / "vx", release) if (results / "vx").exists() else None
    alone_on_disk = "control-plain-confirmed-before-on-disk"
    kept = json.loads((results / "facts.json").read_text(encoding="utf-8")).get(alone_on_disk) if judges else None
    writes = dict(kept, id=alone_on_disk) if kept and (kept["virtax"], kept["rig"]) == (release, "qemu") else None
    stock = sessions(results / "stock", release) if judges and (results / "stock").exists() else None
    in_it = bool(stock) and "qemu" in judges and judges["qemu"][0]["build"] == stock["build"]
    said = [table(rounds.pop(release, []), counted(sorted(results.glob("ours-*"))), release, judges=judges, writes=writes, stock=stock if in_it else None),
            *([of_sessions(stock)] if stock and not in_it else []),
            *(before(rig, x) for rig, (_, *older) in (judges or {}).items() for x in older)]
    put(check, path, said)
    put(check, numbers, [earlier(*x) for x in rounds.items()])


def check(folders, results=ROOT / "results"):
    """Counts these rounds again. The crashes that two judges decide need more than Python alone, and where that is missing it says
    that they were not counted."""
    release = re.search(r"(?m)^version (\S+)$", (ROOT / "tests/qemu/virtax.txt").read_text())[1]
    named = bool(folders)
    folders = list(map(pathlib.Path, folders)) or sorted(x for kind in ("plain-*", "try-*", "ours-*", "github-ours/job-?", "vx") for x in results.glob(kind))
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
        for rig, x in ((rig, x) for rig, builds in judged(root, release).items() for x in builds):
            print(f"{x['crashes']} crashes of {KINDS[rig]} with our build {x['build']}, asked about by run.py: the machine went on after {x['went_on']}, "
                  f"silent for {span(x['silent'], '')} s\n  {root.name}: "
                  + (f"not counted again here, {why}. This is what again.txt says" if why else "both judges were asked again and say so"))
            worst = max(worst, x["went_on"] != x["crashes"])
    if not named:
        try:
            print(on_public_computers(results / "github-ours/all-rounds.txt"))
        except FileNotFoundError as error:
            print(f"Missing: {error.filename}")
            worst = max(worst, 1)
        worst = max(worst, on_the_real_server())
        for name in ("rented-11", "rented-12", "rented-13", "rented-15"):
            worst = max(worst, on_rented_server(results / name))
    return worst


# The oldest Python that runs each counted.py with the programs that it calls. All of them assign inside an expression (3.8), and that of rented-13
# has zip(strict=True) (3.10). Each was run with 3.8, 3.9 and 3.10 on 30 December 2026, but for that
# of rented-15, which calls the one of rented-13.
NEEDS = {"rented-11": (3, 8), "rented-12": (3, 8), "rented-13": (3, 10), "rented-15": (3, 10)}


def on_rented_server(folder):
    """Compare the whole output. Only rented-12 counts crashes separately for each way the server died."""
    name = folder.name
    if sys.version_info < NEEDS[name]:
        print(f"{name}: not counted again here, Python {'.'.join(map(str, NEEDS[name]))} is needed")
        return 0
    try:
        # tests/hundred/count.py reads the compressed raw files in all of these series.
        import gzip  # noqa: F401
        import lzma  # noqa: F401
    except ImportError as error:
        print(f"{name}: not counted again here, Python lacks {error.name}")
        return 0

    try:
        run = subprocess.run([sys.executable, "-I", "-B", folder / "counted.py", folder], capture_output=True)
        if run.returncode:
            why = run.stderr.decode(errors="replace").strip().splitlines()
            print(f"{name}: counted.py failed, " + (why[-1] if why else f"exit {run.returncode}"))
            return 1
        expected = (folder / "counted.txt").read_bytes()
        same = run.stdout.replace(b"\r\n", b"\n") == expected.replace(b"\r\n", b"\n")
        facts = [json.loads(line[5:]) for line in run.stdout.splitlines() if line.startswith(b"FACT ")]
        if name == "rented-12":
            held = [x for x in facts if re.fullmatch(r"rented-12-\w+-held", x["id"])]
            if not held:
                raise ValueError("no held counts")
            count = f"{sum(x['value'] for x in held)} of {sum(x['n'] for x in held)} crashes"
        else:
            rounds, = [x for x in facts if x["id"] == f"{name}-rounds-held"]
            count = f"{rounds['value']} of {rounds['n']} rounds"
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"{name}: could not check the count, {error}")
        return 1
    print(f"{name}: {count} held, one counter asked again of the raw files and two read from their words, "
          + ("same as counted.txt" if same else "differs from counted.txt"))
    return int(not same)


REAL = {"with As You Were": ("b-1", "b-2", "b-3"), "virtax v0.1.19 alone": ("d-makers-1", "d-makers-2", "d-makers-3"),
        "a part of ours left out": ("d-no-disk", "d-no-capture")}


def on_the_real_server(root=ROOT):
    """Count the real-server crashes in docs/EARLIER-BUILDS.md with Python alone, apart from both judges."""
    print("\nThe 8 crashes of the real server, counted from their raw files by a program that was written apart from both judges (tests/second-count):")
    if sys.version_info < (3, 11):
        print("  not counted here, Python 3.11 is needed")
        return 0
    run = subprocess.run([sys.executable, "-I", "-B", root / "tests/second-count/count.py", "--table"], capture_output=True, text=True)
    rows = [[cell.strip() for cell in x.strip("| ").split("|")] for x in run.stdout.splitlines() if re.match(r"\| [bd]-", x)]
    rows = {name: cells for name, *cells in rows}
    if run.returncode or sorted(rows) != sorted(x for names in REAL.values() for x in names):
        print("  not counted: " + (run.stderr.strip().splitlines() or ["it did not name these eight and no other"])[-1])
        return 1
    ends = {"on": "stayed", "RST": "were reset"}
    after = {}
    for kind, names in REAL.items():
        after[kind] = [rows[name][-1] == "WENT ON" for name in names]
        for name, on in zip(names, after[kind]):
            _, first, second, _, wait, _, blocks, _, _ = rows[name]
            there, of = blocks.rstrip("!").split("/")
            old = {ends.get(x.split("/")[0], x) for x in (first, second)}
            print(f"  {name}  {kind}: the machine {'went on' if on else 'started anew'}, "
                  + (f"both old connections {old.pop()}" if len(old) == 1 else f"its old connections: {first} and {second}")
                  + (f", the longest wait for an answer was {int(wait):,} ms" if on else "")
                  + f", {int(there):,} of {int(of):,} blocks of its file were on the disk")
    print("  The machine went on after " + ", ".join(f"{sum(x)} of {len(x)} {'' if kind.startswith('with ') else 'with '}{kind}" for kind, x in after.items()))
    return int([(len(x), sum(x)) for x in after.values()] != [(3, 3), (3, 0), (2, 0)])


def on_public_computers(path):
    """Most of these rounds have no files here, and one is lost: who counts only what is here has to read of it."""
    said = [x.split(" | ")[3] for x in path.read_text(encoding="utf-8").splitlines() if re.match(r"\d+ \| ", x)]
    on, lost, none = (sum(x.startswith(word) for x in said) for word in ("CARRIED ON: ", "LOST: ", "INCOMPLETE: "))
    if on + lost + none != len(said):
        sys.exit(f"{path}: a round has none of the three verdicts")
    kept = sorted(x.name for x in path.parent.glob("lost-*"))
    if len(kept) != lost:
        sys.exit(f"{path}: {lost} rounds are LOST, and the files of {len(kept)} are there")
    return (f"Not counted again here: results/github-ours/all-rounds.txt lists {len(said)} rounds with our build on public computers, those here "
            f"among them. {on} of {on + lost} judged crashes carried on, {lost} LOST, and {none} rounds have no verdict"
            + "".join(f"\nThis counts a lost one again, and ends with 1: ./try check results/github-ours/{x}" for x in kept))


if __name__ == "__main__":
    if len(sys.argv) > 2 and sys.argv[1] == "show":
        without = []
        alone, ours = halves(counted(sys.argv[2:], without))
        if without and not alone + ours:
            sys.exit("\n".join(["No table: there was no crash.", *(said for _, said in without)]))
        found = list(releases(alone + [x for x in ours if x["virtax"]]))
        if len(found) != 1:
            sys.exit(f"these rounds have a crash with {len(found)} releases of virtax, and one table is for one: {', '.join(found)}")
        kept = [] if alone else releases(recorded(["plain-*", "try-*"])).get(found[0], [])
        print(table(alone or kept, ours, found[0], ", recorded" if kept else "", none="no crash, see below" if any(x["ours"] for x, _ in without) else NOT_YET))
        for _, said in without:
            print(f"\nNot in the table: {said}")
        if kept:
            print("\nRecorded: not a round of this computer. Its raw files are in results/, and ./try plain makes a new one here.")
    elif sys.argv[1:] in (["readme"], ["readme", "--check"]):
        readme(len(sys.argv) == 3)
    elif sys.argv[1:2] == ["check"]:
        sys.exit(check(sys.argv[2:]))
    else:
        sys.exit(__doc__)
