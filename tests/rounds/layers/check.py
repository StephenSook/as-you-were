#!/usr/bin/env python3
"""check.py <folder>: what the raw files of one round of layers.sh show. It reads nothing else and believes no summary."""
import json
import pathlib
import re
import sys

MACHINES = 10
# Each machine fills 48 MiB with bytes of its own: one with fewer pages had not begun when its memory was read.
PAGES = 12288
LINE = re.compile(r"^virtax-sum: (\S+) (\S+) (\S+) (\d+) (\d+) ([0-9a-f]{64})$", re.M)
STATUS = re.compile(r"^virtax-sums: (\d+) regions, (\d+) layers, (\d+) pages, armed (true|false), found (true|false)$", re.M)


def main(folder):
    text = {path.name: path.read_text(errors="replace") for path in folder.glob("*.txt")}
    meta = json.loads((folder / "meta.json").read_text())
    faults = text.get("faults.txt", "").splitlines()
    if faults:
        print(f"INVALID {folder.name}: the server died of shadow stack faults: {faults[0][:120]}")
        return 3
    if "broke_off" in meta:
        print(f"INCOMPLETE {folder.name}: the round broke off")
        return 2
    one, two, after = (LINE.findall(text[name]) for name in ("before-1.txt", "before-2.txt", "console.txt"))
    made = re.findall(r"^machine=(\S+) from=(\S+)$", text["machines.txt"], re.M)
    regions = [line for line in two if line[2] != "-"]
    missing = []
    if text["state.txt"].strip() != "armed":
        missing.append(f"the region was not used: {text['state.txt'].strip()}")
    if len(made) != MACHINES or len({machine for machine, _ in made}) != MACHINES:
        missing.append(f"{len(made)} machines were made, not {MACHINES}")
    if len(regions) < MACHINES:
        missing.append(f"{len(regions)} regions of a machine's memory before the crash")
    if len({line[5] for line in regions}) != len(regions):
        missing.append("two machines have the same bytes")
    if any(int(line[4]) < PAGES for line in regions):
        missing.append(f"a machine has fewer than {PAGES} pages")
    if one != two:
        missing.append("the memory still changed before the crash")
    before, found = STATUS.findall(text["before-2.txt"]), STATUS.findall(text["console.txt"])
    if len(before) != 1 or before[0][3:] != ("true", "false"):
        missing.append("nothing says how much the module held before the crash")
    panics, planted = (text["console.txt"].count(f"Kernel panic - not syncing{x}") for x in ("", ": sysrq triggered crash"))
    if panics != 1 or planted != 1:
        missing.append(f"{panics} panics on the console, {planted} of them planted")
    if "layers: done" not in text["console.txt"]:
        missing.append("the Linux after the crash did not come to its end")
    if missing:
        print(f"INCOMPLETE {folder.name}: {'; '.join(missing)}")
        return 2

    now = {line[0]: line for line in after}
    wrong = [f"{line[0]} is not there" if line[0] not in now else f"{line[0]} differs" for line in two if now.get(line[0]) != line]
    wrong += [f"{name} was not there before" for name in now if name not in {line[0] for line in two}]
    wrong += re.findall(r"^layers: a failure: .*$", text["console.txt"], re.M)
    if len(found) != 1 or found[0][3:] != ("true", "true"):
        wrong.append("the module does not say that it found the machines")
    elif found[0][:2] != before[0][:2]:
        wrong.append(f"{' regions and '.join(found[0][:2])} layers in place of {' regions and '.join(before[0][:2])}")
    forks = sum(origin != "image" for _, origin in made)
    print(f"{'DIFFERS' if wrong else 'SAME'} {folder.name}: {len(made)} machines, {forks} of them made from points; {before[0][1]} "
          f"layers, {before[0][2]} pages in a region of {meta['region_mib']} MiB; {sum(now.get(line[0]) == line for line in two)} of "
          f"{len(two)} regions have the same names and the same SHA-256 after the crash")
    for what in wrong:
        print(f"  {what}")
    return 1 if wrong else 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(pathlib.Path(sys.argv[1])))
