#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""third-repaired.py against copies of published rounds in which the machine's clock was changed on purpose. test_third.py [<the folder results>]

The copies are made by results/rented-12/planted-steps.py. Each case has the words that have to be in the last line of the repaired
counter, and the last line of the counter as it was before stands under it. Ends with 1 when a case is not as it has to be. When a planted time has one digit
more than the recorded one, the text does not fit the packets' lengths any more, and the counter says that too ("byte totals differ")."""
import gzip
import importlib.util
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
RESULTS = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else HERE.parent.parent
OLD = Path(sys.argv[2]).resolve() if len(sys.argv) > 2 else None  # The counter as it was, when it lies here
spec = importlib.util.spec_from_file_location("planted", RESULTS / "rented-12/planted-steps.py")
planted = importlib.util.module_from_spec(spec)
spec.loader.exec_module(planted)

HELD, JUMP, AHEAD, BEHIND = "HELD through 1", "unexplained uptime jump", "machine's clock ahead", "machine's clock behind"
CASES = [  # what it is, the round, line of the spoken ones, seconds, line of the answers, what the last line has to have
    ("as it was recorded, lines held back", "lockup-2", None, HELD),
    ("as it was recorded, lines held back", "lockup-3", None, HELD),
    ("as it was recorded, one line held back", "lockup-1", None, HELD),
    ("as it was recorded, no hang", "write-1", None, HELD),
    ("5 s forward", "write-1", (1123, 5.0), JUMP),
    ("5 s forward, long after the late lines", "lockup-2", (1500, 5.0), JUMP),
    ("5 s back", "lockup-3", (1300, -5.0), "uptime reversed"),
    ("40 s forward among the late lines", "lockup-2", (1100, 40.0), JUMP),
    ("30 s forward among the late lines, where the machine had stood still", "lockup-2", (960, 30.0), JUMP),
    ("20 s forward there: the case that the second reading of rented-12 missed", "lockup-2", (960, 20.0), AHEAD),
    ("20 s forward among the late lines, and no time gets one digit more", "lockup-2", (1000, 20.0), AHEAD),
    ("3 s forward there", "lockup-2", (1000, 3.0), AHEAD),
    ("1.5 s forward there", "lockup-2", (1000, 1.5), AHEAD),
    ("3 s forward at the last late line but one", "lockup-3", (612, 3.0), AHEAD),
    ("20 s forward in both connections", "lockup-2", (960, 20.0, 1146), AHEAD),
    ("half a second forward there: under the second that is allowed, so it is not seen", "lockup-2", (1000, 0.5), HELD),
]


def slow(folder, first, by, back=10**9):
    """From this line on the machine's clock goes at half its speed until it is `by` seconds behind. At the line `back` it jumps back to the time."""
    def lose(number):
        return min(by, 0.05 * (number - first)) if first <= number < back else 0.0
    text, out = (folder / "listens.txt").read_text(encoding="utf-8"), []
    for line in text.splitlines(True):
        w = line.split()
        out.append(line.replace(f" {w[7]} ", f" {float(w[7]) - lose(int(w[2])):.3f} ", 1) if len(w) > 8 else line)
    (folder / "listens.txt").write_bytes("".join(out).encode())
    rows = []
    for line in gzip.decompress((folder / "numbers.txt.gz").read_bytes()).decode().splitlines(True):
        w = line.split()
        rows.append(line.replace(f" {w[5]} ", f" {float(w[5]) - lose(int(w[1])):.3f} ", 1) if w[0] == "say" else line)
    (folder / "numbers.txt.gz").write_bytes(gzip.compress("".join(rows).encode()))


def last(program, folder):
    said = subprocess.run([sys.executable, "-I", "-B", program, folder], capture_output=True, text=True).stdout.strip().splitlines()
    return said[-1] if said else "no word"


def main():
    red = 0
    with tempfile.TemporaryDirectory() as room:
        def look(number, what, folder, want):
            nonlocal red
            said = last(HERE / "third-repaired.py", folder)
            fine = said == want if want.startswith("HELD") else want in said and not said.startswith("HELD")
            red += not fine
            print(f"{'ok ' if fine else 'RED'} {number:2} {what}\n       {said}" + (f"\n       before the repair: {last(OLD, folder)}" if OLD else ""))
        for number, (what, name, step, want) in enumerate(CASES, 1):
            folder = Path(room) / str(number)
            planted.main(RESULTS / "rented-12" / name, folder, *(step or (1, 0.0))) if step else unpack(RESULTS / "rented-12" / name, folder)
            look(number, f"{name}: {what}", folder, want)
        folder = Path(room) / "slow"
        unpack(RESULTS / "rented-12/write-1", folder)
        slow(folder, 1040, 2.0)
        look(len(CASES) + 1, "write-1: the clock loses 2 s little by little and never goes back", folder, BEHIND)
        # What the repair costs. To it these look like lines that were held back, and only the counter as it was tells them.
        for number, by in enumerate((3.0, 5.0, 10.0), len(CASES) + 2):
            folder = Path(room) / f"back-{by}"
            unpack(RESULTS / "rented-11/round-1", folder)
            slow(folder, 1400, by, 1400 + int(by * 20) + 60)
            look(number, f"round-1 of rented-11: the clock falls {by:.0f} s behind and then jumps back to the time. THE REPAIRED COUNTER DOES NOT SEE IT", folder, "HELD through 2")
            if OLD and JUMP not in last(OLD, folder):
                red += 1
                print("RED    the counter as it was does not see it either")
    print(f"{len(CASES) + 4} cases, {red} RED")
    return bool(red)


def unpack(source, target):
    import lzma
    for path in source.rglob("*"):
        if path.is_file():
            to = target / path.relative_to(source)
            to.parent.mkdir(parents=True, exist_ok=True)
            to.with_name(to.name.removesuffix(".xz")).write_bytes(lzma.decompress(path.read_bytes()) if path.suffix == ".xz" else path.read_bytes())


if __name__ == "__main__":
    sys.exit(main())
