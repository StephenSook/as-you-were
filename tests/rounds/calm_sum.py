"""calm_sum.py <folder of calm.sh> <kind>...: for each kind of server and each state of it, what the caller on the old
connection heard, and what the computer under the server and the server itself said of their processors, memory and drives.
Ends with 1 when one state of these kinds is missing."""
import collections
import gzip
import json
import pathlib
import sys

folder, kinds = pathlib.Path(sys.argv[1]), sys.argv[2:]
STATES = {"ours": ["ours", "no-net", "no-watch", "again"]}
missing = []


def share(first, last):
    """steal and work, in per cent of all processors, between two lines of /proc/stat"""
    spent = [b - a for a, b in zip(first[:8], last[:8])]
    whole = sum(spent) or 1
    return 100 * spent[7] / whole, 100 * (whole - spent[3] - spent[4]) / whole


def computer(start, stop):
    stat, waits, free, swap = [], collections.defaultdict(list), [], []
    for line in (folder / "computer.txt").read_text().splitlines():
        word = line.split()
        if word[0] == "PAUSE" or not start <= int(word[1]) < stop:
            continue
        if word[0] == "STAT":
            stat.append([int(x) for x in word[4:]])
        elif word[0] == "WAITS":
            waits[word[2]].append(int(next(x for x in word if x.startswith("total=")).split("=")[1]))
        elif word[0] == "MEMORY":
            free.append(int(word[word.index("MemAvailable:") + 1]) // 1024)
        elif word[0] == "SWAP":
            swap.append(int(word[word.index("pswpout") + 1]))
    if len(stat) < 2 or len(free) < 2:
        return "the computer said nothing"
    steal, work = share(stat[0], stat[-1])
    waited = " ".join(f"{name} {100 * (x[-1] - x[0]) / ((len(x) - 1) * 5e6):.0f}%" for name, x in waits.items())
    return f"computer: work {work:.0f}%, steal {steal:.1f}%, waits for {waited}, least free {min(free)} MiB, {swap[-1] - swap[0]} pages swapped out"


def server(kind, start, stop):
    """from the watch in the server. Its lines have the server's own uptime, and one line of each second has the time of day too"""
    files = sorted(kind.glob("*-watch.txt.gz"))
    day = [(int(x.split()[1]), float(x.split()[2])) for x in (folder / "computer.txt").read_text().splitlines() if x.startswith("STAT")]
    if not files or not day:
        return "the server wrote nothing down"
    offset = day[0][1] - day[0][0] / 1e9
    start, stop = start / 1e9 + offset, stop / 1e9 + offset
    stat, now, waits, threads = [], 0, collections.defaultdict(list), {}
    with gzip.open(max(files, key=lambda x: x.stat().st_size), "rt", errors="replace") as lines:
        inside = []
        for line in lines:
            word = line.split()
            # T, then L with the time of day, then S, C, W and D of the same second.
            if word[0] == "T":
                inside.append(word)
                continue
            if word[0] == "L":
                now = float(word[2])
                if start <= now < stop:
                    for task in inside:
                        text = " ".join(task[2:])
                        name, rest = text[text.index("(") + 1:text.rindex(")")], text[text.rindex(")") + 2:].split()
                        threads.setdefault((task[2], name), []).append(int(rest[11]) + int(rest[12]))
                inside = []
            elif start <= now < stop and word[0] == "S":
                stat.append([int(x) for x in word[3:]])
            elif start <= now < stop and word[0] == "W" and word[2] in ("cpu", "memory", "io"):
                waits[word[2]].append(int(next(x for x in word if x.startswith("total=")).split("=")[1]))
    if len(stat) < 2:
        return "the server wrote nothing down in this time"
    steal, work = share(stat[0], stat[-1])
    waited = " ".join(f"{name} {100 * (x[-1] - x[0]) / ((len(x) - 1) * 5e6 or 1):.0f}%" for name, x in waits.items())
    busy = sorted(((x[-1] - x[0]) / (stop - start), name) for (_, name), x in threads.items())[::-1][:4]
    return f"server: work {work:.0f}%, steal {steal:.1f}%, waits for {waited}, busiest threads of the monitor: " + ", ".join(f"{name} {x:.0f}%" for x, name in busy if x >= 1)


print(f"{'kind':8}{'state':10}{'up s':>7}{'answers':>9}{'middle ms':>11}{'9 of 10':>9}{'longest s':>11}{'over 1 s':>10}{'over 15 s':>11}{'silent in all':>15}{'new conn. failed':>18}")
for name in kinds:
    kind, wanted, took = folder / name, list(STATES.get(name, [name])), "-"
    if (kind / "start-ns.txt").exists():
        a, b = map(int, (kind / "start-ns.txt").read_text().split())
        took = f"{(b - a) / 1e9:.1f}"
    if (kind / "states.txt").exists():
        said = [json.loads(x) for x in (kind / "caller.jsonl").open() if x.endswith("\n")]
        new = [x.split(" ", 1) for x in (kind / "new.txt").read_text().splitlines() if x[:1].isdigit()]
        states = [x.split() for x in (kind / "states.txt").read_text().splitlines()]
        for (start, state), (stop, _) in zip(states[::2], states[1::2]):
            start, stop = int(start), int(stop)
            waits, asked = [], None
            for x in said:
                if "asked" in x:
                    asked = x["ns"]
                elif "answer" in x and asked:
                    if start <= asked < stop:
                        waits.append((x["ns"] - asked) / 1e9)
                    asked = None
            if asked and asked < stop:  # the last question was never answered
                waits.append((stop - max(asked, start)) / 1e9)
            waits.sort()
            failed = [x for t, x in new if start <= int(t) < stop]
            bad = sum('"answered"' not in x for x in failed)
            if not waits:
                continue
            wanted.remove(state)
            print(f"{name:8}{state:10}{took:>7}{len(waits):9}{waits[len(waits) // 2] * 1000:11.2f}{waits[len(waits) * 9 // 10] * 1000:9.1f}{waits[-1]:11.2f}"
                  f"{sum(x > 1 for x in waits):10}{sum(x > 15 for x in waits):11}{sum(x for x in waits if x > 1):15.1f}{f'{bad} of {len(failed)}':>18}")
            print(f"{'':18}{computer(start, stop)}")
            print(f"{'':18}{server(kind, start, stop)}")
            took = ""
    for state in wanted:
        missing.append(f"{name}/{state}")
        print(f"{name:8}{state:10}{took:>7}  NOT PLAYED")
if missing or not kinds:
    print(f"MISSING {len(missing)}: {' '.join(missing)}")
    sys.exit(1)
