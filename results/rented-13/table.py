#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The table of the rounds of part 3, out of their files: table.py <the folder with round-1, round-2, ...>

For each round: the two processors, the word, what the repaired third counter says beside it, how long the connection that asks and the one that
listens were silent at each crash, the first yes of `raise status` after it, whether the second Linux waited for a USB controller (its log says "xHCI HW
not ready"), whether an interrupt of the dead Linux was left ("Stale ISR", or the build says that it ended one), and whether the journal of the logins was whole."""
import json
import lzma
from pathlib import Path
import re
from statistics import median
import sys

WAITED, STALE = re.compile(r"(\S+): xHCI HW not ready after (\d+) sec"), re.compile(r"Stale ISR|were left in it and are ended now")


def text(folder, name):
    for path, read in ((folder / name, Path.read_bytes), (folder / f"{name}.xz", lambda p: lzma.decompress(p.read_bytes()))):
        if path.exists():
            return read(path).decode(errors="replace")
    return ""


def log_after(folder, crash):
    """The kernel's log after this crash: a part of one file here, and a file of its own as the programs wrote it."""
    return text(folder, f"after-{crash}-kernel.txt") or (re.findall(rf"^== after crash {crash}\n(.*?)(?=^== after crash |\Z)", text(folder, "after-kernel.txt"), re.M | re.S) or [""])[0]


def last(folder, name):
    return (text(folder, name).strip().splitlines() or ["(nothing)"])[-1]


def one(folder):
    rows = [json.loads(line) for line in text(folder, "rounds.jsonl").splitlines()]
    logs = [log_after(folder, row["crash"]) for row in rows]
    return dict(number=int(folder.name.split("-")[1]), word=last(folder, "word.txt"), third=last(folder, "third-count.txt"), repaired=last(folder, "third-count-repaired.txt"), rows=rows,
                waited=[(m[1], int(m[2])) if (m := WAITED.search(log)) else None for log in logs], stale=[bool(STALE.search(log)) for log in logs], whole="CONTINUITY HELD" in text(folder, "logins.txt"), log=[bool(log) for log in logs])


def main(folder):
    rounds = sorted((one(f) for f in folder.iterdir() if re.fullmatch(r"round-\d+", f.name)), key=lambda r: r["number"])
    s, pair = (lambda ms: f"{ms / 1000:.1f}"), (lambda values: " and ".join(values))
    print("| Round | Processors | Word | Crash 1: the one that asks was silent, the one that listens | Crash 2 | First yes of `raise status` after each | Waited for a USB controller | An interrupt was left | The journal of the logins |")
    print("|---|---|---|---|---|---|---|---|---|")
    for r in rounds:
        silences = [f"{s(row['silent_ms'])} and {s(row['listener_silent_ms'])} s" for row in r["rows"]] + ["no crash"] * (2 - len(r["rows"]))
        yes = pair([f"{s(row['after_panic_ms']['protected'])} s" if "protected" in row["after_panic_ms"] else "none" for row in r["rows"]])
        said = lambda values: pair([f"crash {n}" for n, v in enumerate(values, 1) if v]) or "no"
        word = r["word"] if r["word"] == "HELD" else f"**{r['word'].split(':')[0]}**"
        word += "" if r["repaired"].startswith("HELD") == r["third"].startswith("HELD") else ", and the repaired counter says otherwise"
        print(f"| {r['number']} | {', '.join(str(row['processor']) for row in r['rows'])} | {word} | {silences[0]} | {silences[1]} | {yes} | {said(r['waited'])} | {said(r['stale'])} | {'whole' if r['whole'] else 'not known'} |")
    held = sum(r["word"] == "HELD" for r in rounds)
    print(f"\n{len(rounds)} rounds, {held} HELD, {sum(len(r['rows']) for r in rounds)} crashes, {sum(all(r['log']) and len(r['log']) == 2 for r in rounds)} rounds with the log after both")
    for n in (0, 1):
        rows = [(r["rows"][n], r["waited"][n], r["stale"][n]) for r in rounds if len(r["rows"]) > n]
        if not rows:
            continue
        of = lambda key: [row[key] / 1000 for row, _, _ in rows]
        middle = lambda values: f"{min(values):.1f} to {max(values):.1f} s, in the middle {median(values):.1f}"
        print(f"crash {n + 1}: silent, the one that asks {middle(of('silent_ms'))}; the one that listens {middle(of('listener_silent_ms'))}; the first machine goes on after {middle(of('goes_on_ms'))}; "
              f"first yes after {middle([row['after_panic_ms']['protected'] / 1000 for row, _, _ in rows])}; memory that stays away at most {max(row['away_mib'] for row, _, _ in rows):.1f} MiB; "
              f"waited for a USB controller in {sum(bool(w) for _, w, _ in rows)} of {len(rows)} ({', '.join(sorted({w[0] for _, w, _ in rows if w})) or 'none'}); an interrupt was left in {sum(st for _, _, st in rows)}")
    print(f"the repaired third counter says HELD in {sum(r['repaired'].startswith('HELD') for r in rounds)}; the journal of the logins was whole in {sum(r['whole'] for r in rounds)}")


if __name__ == "__main__":
    main(Path(sys.argv[1]))
