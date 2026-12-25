"""beat_sum.py <folder of beat.sh> <word>...: what the caller heard in each state, and beside each look of raise-watch and
each of its parts. Ends with 1 when one state is missing."""
import collections
import json
import pathlib
import sys

folder, wanted = pathlib.Path(sys.argv[1]), sys.argv[2:]
NAMES = {"no-net": ["no-net-1", "net-1", "no-net-2", "net-2"]}
LOOKS = ["timer", "timer-whole", "hand", "whole", "day", "settle", "raise-loaded"]
missing = []


def line(waits):
    waits = sorted(waits)
    return (f"{len(waits):8}{waits[len(waits) // 2] * 1000:11.2f}{waits[len(waits) * 9 // 10] * 1000:9.1f}{waits[len(waits) * 99 // 100] * 1000:9.1f}"
            f"{waits[-1]:11.2f}{sum(x > 1 for x in waits):10}")


for kind in ["alone"] * ("alone" in wanted) + ["ours"]:
    states = [name for word in wanted if word != "alone" for name in NAMES.get(word, [word])] if kind == "ours" else ["alone"]
    path = folder / kind
    if not (path / "inside.txt").exists():
        missing += [f"{kind}/{x}" for x in states]
        continue
    inside = [x.split() for x in (path / "inside.txt").read_text().splitlines()]
    # Each line of the server came here a moment after it was written. The shortest way of all is the best word on the two clocks.
    offset = min(int(x[0]) / 1e9 - float(x[1]) for x in inside)
    answers, asked = [], None
    for x in (json.loads(x) for x in (path / "caller.jsonl").open() if x.endswith("\n")):
        if "asked" in x:
            asked = x["ns"] / 1e9 - offset
        elif "answer" in x and asked:
            answers.append((asked, x["ns"] / 1e9 - offset))
            asked = None
    marks = [(float(x[1]), x[2], x[3]) for x in inside if x[2] in ("STATE", "END")]
    runs = [(x[3], float(x[4]), float(x[5]), next((int(y[4:]) / 1e9 for y in x[6:] if y[4:].isdigit()), None)) for x in inside if x[2] == "RUN"]
    if asked:
        answers.append((asked, max(float(inside[-1][1]), asked)))  # never answered
    print(f"{kind}: state   s  answers  middle ms  9 of 10  99 of 100  longest s  over 1 s  | over 1 s and no look of raise-watch at that time")
    for (start, _, name), (end, _, _) in zip([x for x in marks], marks[1:]):
        if name not in states:
            continue
        here = [(a, b) for a, b in answers if start <= a < end]
        if not here:
            continue
        states.remove(name)
        looks = [(s, e) for what, s, e, _ in runs if what in LOOKS]
        alone = [(round(a - start, 1), round(b - a, 2)) for a, b in here if b - a > 1 and not any(a < e + 0.5 and b > s for s, e in looks)]
        kinds = collections.Counter(what for what, s, _, _ in dict.fromkeys(runs) if what in LOOKS and start <= s < end)
        print(f"  {name:12}{end - start:5.0f}{line([b - a for a, b in here])}  | {len(alone)}: {alone[:12]}"
              + "".join(f", {count} looks: {what}" for what, count in sorted(kinds.items())))
    missing += [f"{kind}/{x}" for x in states]
    # A look of another kind than the state wants, and why the timer's look was one at everything.
    for x in inside:
        if x[2] in ("WRONG", "BECAUSE"):
            print("  " + " ".join(x[1:]))
        if x[2] == "WRONG":
            missing.append(f"{kind}/{x[3]}")
    seconds = [(float(x[1]), float(x[3]), float(x[5])) for x in inside if x[2] == "U"]
    beside = collections.defaultdict(list)
    for what, start, end, spent in dict.fromkeys(runs):
        near = [b - a for a, b in answers if a < end + 0.5 and b > start]
        if near:
            before = [x[1] for x in seconds if x[0] <= start]
            after = [x[1] for x in seconds if x[0] >= end]
            read = after[0] - before[-1] if before and after else 0
            beside[what].append((max(near), end - start, spent, start, read))
    for what, all_of_it in sorted(beside.items()):
        longest = sorted((x[0] for x in all_of_it), reverse=True)
        took = sorted(x[1] for x in all_of_it)
        spent = sorted(x[2] for x in all_of_it if x[2])
        print(f"  beside {what:15} {len(all_of_it):3} times, it took {took[len(took) // 2]:6.2f} s in the middle, {took[-1]:.2f} s at most"
              + (f", {spent[len(spent) // 2]:.2f} s of a processor" if spent else "")
              + f", {max(x[4] for x in all_of_it):.0f} MiB read from the drive at most"
              + f"; longest answer meanwhile: {' '.join(f'{x:.2f}' for x in longest[:12])} s")
    timer = sorted(x[3] for x in beside["timer"])
    if timer:
        print("  from one look of the timer to the next, s:", " ".join(f"{b - a:.1f}" for a, b in zip(timer, timer[1:])))
    moves = collections.defaultdict(list)
    for x in (path / "moves.txt").read_text().splitlines() if (path / "moves.txt").exists() else []:
        if " processor=" in x:
            at, who, _, count, _ = x.split()
            moves[who].append((int(at) / 1e9, int(count[6:])))
    for who, all_of_it in sorted(moves.items()):
        (first, few), (last, many) = all_of_it[0], all_of_it[-1]
        if last > first:
            print(f"  {who} of the server moved {many - few} times to another real processor in {last - first:.0f} s")
    if seconds:
        print(f"  memory that programs could still have, MiB: {min(x[2] for x in seconds):.0f} to {max(x[2] for x in seconds):.0f}")
if missing or not wanted:
    print(f"MISSING {len(missing)}: {' '.join(missing)}")
    sys.exit(1)
