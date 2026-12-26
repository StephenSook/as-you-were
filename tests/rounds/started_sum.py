"""Counts from the raw files how often the program of each machine of results/started-twice was started.

  started_sum.py <folder>            prints starts.txt again, from the folder's raw.tar.xz
  started_sum.py --check <folder>    ends with 1 if starts.txt, plays/ or restart-and-sleep.txt says something else

The series are two sides with two programs each, five starts with the server's drive held and five without: 40 starts. One
more or one less is refused, and so is a start whose own line of its result says something else than its logs."""
from pathlib import Path
import re
import sys
import tarfile
import tempfile

SERIES = {"s1": ("virtax alone", "sleeps"), "d1": ("virtax alone", "has a port"),
          "o2-play": ("our build", "sleeps"), "o2-door": ("our build", "has a port")}
HEAD = ("# play | side | the program | the server's drive | starts in init's log | lines in /started | \"Address in use\" | "
        "the machine at the end | tries the worker gave up | ms from its start to init's answer")


def unpacked(folder, to):
    with tarfile.open(folder / "raw.tar.xz") as packed:
        packed.extractall(to, filter="data")
    return to


def text(path):
    return path.read_text(encoding="utf-8", errors="replace")


def ended(said):
    return said.rstrip("\n") + "\n"


def plays(raw):
    """The names of all starts of the series, in the order of starts.txt."""
    names = [f"{series}-{i}-{drive}" for series in SERIES for drive in ("slow", "fast") for i in range(1, 6)]
    there = {p.name for p in (raw / "slow").iterdir() if p.is_dir() and re.fullmatch(rf"({'|'.join(SERIES)})-\d+-\w+", p.name)}
    if there != set(names):
        raise ValueError(f"these are not the 40 starts of the series: {' '.join(sorted(there ^ set(names)))}")
    return names


def row(raw, name):
    """One start, from what init and the worker wrote down."""
    folder, (series, _, drive) = raw / "slow" / name, name.rsplit("-", 2)
    side, program = SERIES[series]
    said, result = text(folder / "said"), text(folder / "result").strip()
    after = text(folder / "after") if (folder / "after").exists() else ""
    runs, gave_up = said.count("INFO the command runs"), said.count("did not answer within")
    state, answers = re.search(r"the machine is (\w+)", result), re.findall(r"took_ms=(\d+)", said)
    if not state or not answers or f"gave up {gave_up} tries" not in result:
        raise ValueError(f"{name}: its logs do not say what its result says")
    lines = "-"
    if program == "sleeps":  # This program writes one line into /started each time it starts.
        started = said.split("=== /started\n")[1].split("=== processes")[0]
        lines = len(re.findall(r"^[0-9a-f]{8}-[0-9a-f-]{27}$", started, re.M))
    starts = "not known, its log went with it"
    if state[1] == "running":
        starts = runs
        if not re.search(rf"(init's log: |program ){runs}\b", result) or lines not in ("-", runs):
            raise ValueError(f"{name}: its logs do not say what its result says")
    used = "yes" if "Address in use" in after + said else "no"
    return " | ".join(map(str, (name, side, program, drive, starts, lines, used, state[1], gave_up, answers[-1])))


def starts(raw):
    return "\n".join([HEAD, *(row(raw, name) for name in plays(raw))]) + "\n"


def differs(raw, folder):
    """The files of the folder that say something else than the raw ones."""
    try:
        made = {"starts.txt": starts(raw)}
    except ValueError as error:
        return [f"starts.txt: {error}"]
    made |= {f"plays/{name}.txt": ended(text(raw / "slow" / f"{name}.txt")) for name in plays(raw)}
    made["restart-and-sleep.txt"] = ended(text(raw / "o2-extra.txt"))
    there = {"starts.txt", "restart-and-sleep.txt", *(f"plays/{p.name}" for p in (folder / "plays").iterdir())}
    return sorted(name for name in there | set(made) if name not in there or text(folder / name) != made.get(name))


def main(words):
    check = words[:1] == ["--check"]
    if len(words) != 1 + check:
        sys.exit(__doc__)
    folder = Path(words[-1])
    with tempfile.TemporaryDirectory() as to:
        raw = unpacked(folder, Path(to))
        if not check:
            sys.stdout.write(starts(raw))
        elif wrong := differs(raw, folder):
            sys.exit("the raw files say something else: " + ", ".join(wrong))


if __name__ == "__main__":
    main(sys.argv[1:])
