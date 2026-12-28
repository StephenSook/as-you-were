#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""A long row of chain.py whose moments a beacon picked, for its page: one line on the whole of it, and the times by the hour.

  hours.py <folder>

It reads rounds.jsonl, draws.jsonl, meta.json, stopped.txt when there is one, and what the loop's own count and the second one say. An hour counts
from the moment that the first number was named, and an hour without a crash has its line too."""
import json
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import beacon  # noqa: E402


def read(folder):
    """The rounds, each with the moment at which its crash was due, and all draws. A loss can leave one draw without a round."""
    rounds, draws = ([json.loads(line) for line in (folder / name).read_text().splitlines()] for name in ("rounds.jsonl", "draws.jsonl"))
    if not rounds or [one["crash"] for one in rounds] != list(range(1, len(rounds) + 1)) or len(draws) - len(rounds) not in (0, 1) or [one["crash"] for one in draws] != list(range(1, len(draws) + 1)):
        sys.exit(f"{folder}: the rounds and the draws do not fit together")
    return [(one, draw["due"] + beacon.GRACE + draw["pause"]) for one, draw in zip(rounds, draws)], draws


def line(folder, rounds, draws):
    crashes, whole = len(rounds), sum(not one["wrong"] for one, _ in rounds)
    last = draws[-1]["due"] + beacon.GRACE + draws[-1]["pause"]
    took = f"{crashes:,} crashes in {(last - draws[0]['named']) / 3600:.1f} hours"
    held = (folder / "second-count.txt").read_text().endswith("\nHELD\n") and (folder / "own-count.txt").read_text().count(": HELD: ") == 2
    if (stopped := folder / "stopped.txt").exists():
        return f"**{took}, and then the row ended. The server was protected again after each of these and whole after {whole:,} of {crashes:,}. {stopped.read_text().strip()}**"
    if not held:
        return f"**{took}. A counter does not say HELD: see own-count.txt and second-count.txt. The server was protected again after each one and whole after {whole:,} of {crashes:,}.**"
    meta = json.loads((folder / "meta.json").read_text())
    # No number is named after the hours are over, so the last crash is the first one due after them, or it came less than a round before.
    if crashes == meta["crashes_asked"]:
        why = "It had all the crashes that were asked for."
    elif meta["hours"] and last + rounds[-1][0]["whole_s"] >= draws[0]["named"] + meta["hours"] * 3600:
        why = "The clock ended the row."
    else:
        why = "Its files do not say why it ended."
    return (f"**{took}, and the machine and both connections went on through all of them. The server was protected again after each one and whole after "
            f"{whole:,} of {crashes:,}. {why}**")


def by_the_hour(rounds, begin):
    rows = ["| Hour | Crashes | Silence, middle, ms | Silence, most, ms | Protected again after, middle, s | most, s | Stays away, most, MiB | Not whole | Load, most |", "|---" * 9 + "|"]
    for hour in range(int((rounds[-1][1] - begin) // 3600) + 1):
        its = [one for one, at in rounds if (at - begin) // 3600 == hour]
        if not its:
            rows.append(f"| {hour + 1} | 0 |" + " |" * 7)
            continue
        silent = [max(one["silent_ms"], one["listener_silent_ms"]) for one in its]
        protected, away = [one["after_panic_ms"]["protected"] / 1000 for one in its], [one["away_mib"] for one in its if one["away_mib"] is not None]
        rows.append(f"| {hour + 1} | {len(its)} | {statistics.median(silent):,.0f} | {max(silent):,} | {statistics.median(protected):.1f} | {max(protected):.1f} | "
                    f"{f'{max(away):,.0f}' if away else 'not known'} | {sum(bool(one['wrong']) for one in its)} | {max(one['load'][0] for one in its):.1f} |")
    return "\n".join(rows)


def main(folder):
    rounds, draws = read(folder)
    longest = max(rounds, key=lambda one: max(one[0]["silent_ms"], one[0]["listener_silent_ms"]))[0]
    wrong = [str(one["crash"]) for one in draws if beacon.wrong(one)]
    print("\n\n".join([
        line(folder, rounds, draws),
        f"The longest silence was {max(longest['silent_ms'], longest['listener_silent_ms']):,} ms, at crash {longest['crash']}, {longest['panic_utc']} UTC.",
        by_the_hour(rounds, draws[0]["named"]),
        f"The longest wait for a number of the beacon was {max(one['came'] - one['due'] for one in draws):.2f} s after it was due, and {sum(one['missed'] for one in draws)} questions "
        f"had no answer. {len(draws):,} draws, " + (f"wrong: crash {', '.join(wrong)}" if wrong else "none wrong") + "."]))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(Path(sys.argv[1]))
