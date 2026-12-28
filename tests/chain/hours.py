#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""A long row of chain.py whose moments a beacon picked, for its page: one line on the whole of it, and the times by the hour.

  hours.py <folder>

The line comes whatever the row was: also when a fault ended it at its first crash or before it, when somebody stopped it, and when a file
of its end is missing. It says that all was held only when the loop's own count, the second one and the third one say so for each crash that
the server's console shows (panics.txt). A crash that has no entry in rounds.jsonl is not among those that held.

An hour counts from the moment that the first number of the beacon was named, and an hour without a crash has its line too. The times are
those of the crashes that held: one that ended the row has none."""
import json
import lzma
from pathlib import Path
import statistics
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import beacon  # noqa: E402


def text(folder, name):
    """What the file says, or nothing when it is not there."""
    if (packed := folder / f"{name}.xz").exists():
        return lzma.open(packed, "rt").read()
    return (folder / name).read_text() if (folder / name).exists() else ""


def read(folder):
    """The crashes that held, each with the moment at which it was due, and all draws. A loss can leave one draw without an entry."""
    held, draws = ([json.loads(line) for line in text(folder, name).splitlines()] for name in ("rounds.jsonl", "draws.jsonl"))
    if any([one["crash"] for one in its] != list(range(1, len(its) + 1)) for its in (held, draws)) or len(draws) - len(held) not in (0, 1):
        sys.exit(f"{folder}: the rounds and the draws do not fit together")
    return [(one, moment(draw)) for one, draw in zip(held, draws)], draws


def moment(draw):
    return draw["due"] + beacon.GRACE + draw["pause"]


def counts(folder, crashes):
    """What each of the three counting programs says, and whether all of them say that every crash was held."""
    own, second, third = text(folder, "own-count.txt"), text(folder, "second-count.txt"), text(folder, "third-count.txt").strip()
    says = [None if not own else "HELD" if own.count(": HELD: ") == 2 else "LOST",
            None if not second else "HELD" if second.endswith("\nHELD\n") else "LOST",
            None if not third else "LOST"]
    if (last := third.splitlines()[-1] if third else "").startswith("HELD through "):
        says[2] = "HELD" if last == f"HELD through {crashes}" else f"{last} of {crashes}"
    words = [f"{name} is not there" if one is None else f"{name} {'says ' if name.startswith('the loop') else ''}{one}" for name, one in zip(("the loop's own", "the second", "the third"), says)]
    return "Of the three counts " + ", ".join(words) + ".", says == ["HELD"] * 3


def whole(held):
    return f"whole after {sum(not one['wrong'] for one, _ in held):,} of {len(held):,}"


def line(folder, held, draws):
    crashes = len(text(folder, "panics.txt").splitlines())
    said, all_held = counts(folder, crashes)
    stopped, meta = text(folder, "stopped.txt").strip(), json.loads(text(folder, "meta.json") or "{}")
    minutes = int(moment(draws[-1]) - draws[0]["named"]) // 60 if draws else 0
    took = f"{crashes:,} crash{'' if crashes == 1 else 'es'}" + (f" in {minutes // 60} h {minutes % 60} min" if crashes else "")
    # No number is named after the hours are over, so the clock ended a row only when its last crash and what came after it reach that far,
    # and when that crash came to its end.
    if stopped:
        why = f"It wrote: {stopped}{'' if stopped.endswith('.') else '.'} It calls a crash a round."
    elif crashes and crashes == len(held) == meta.get("crashes_asked"):
        why = "It had all the crashes that were asked for."
    elif held and crashes == len(held) and meta.get("hours") and held[-1][1] + held[-1][0]["whole_s"] >= draws[0]["named"] + meta["hours"] * 3600:
        why = "The clock ended the row."
    else:
        why = "Its files do not say why it ended."
    if crashes and crashes == len(held) and all_held and not stopped:
        return f"**{took}, and the machine and both connections went on through all of them. The server was protected again after each one and {whole(held)}. {why}**"
    after = f"The server was protected again after each of the {len(held):,} and {whole(held)}. " if held else ""
    return f"**{took}{f': the program that played them counted {len(held):,} as held' if crashes else ''}, and then the row ended. {after}{why} {said}**"


def by_the_hour(held, begin):
    rows = ["| Hour | Crashes | Silence, middle, ms | Silence, most, ms | Protected again after, middle, s | most, s | Stays away, most, MiB | Not whole | Load, most |", "|---" * 9 + "|"]
    for hour in range(int((held[-1][1] - begin) // 3600) + 1):
        its = [one for one, at in held if (at - begin) // 3600 == hour]
        if not its:
            rows.append(f"| {hour + 1} | 0 |" + " |" * 7)
            continue
        silent = [max(one["silent_ms"], one["listener_silent_ms"]) for one in its]
        protected, away = [one["after_panic_ms"]["protected"] / 1000 for one in its], [one["away_mib"] for one in its if one["away_mib"] is not None]
        rows.append(f"| {hour + 1} | {len(its)} | {statistics.median(silent):,.0f} | {max(silent):,} | {statistics.median(protected):.1f} | {max(protected):.1f} | "
                    f"{f'{max(away):,.0f}' if away else 'not known'} | {sum(bool(one['wrong']) for one in its)} | {max(one['load'][0] for one in its):.1f} |")
    return "\n".join(rows)


def main(folder):
    held, draws = read(folder)
    parts = [line(folder, held, draws)]
    if held:
        longest = max((one for one, _ in held), key=lambda one: max(one["silent_ms"], one["listener_silent_ms"]))
        parts += [f"The longest silence at the {len(held):,} crashes that held was {max(longest['silent_ms'], longest['listener_silent_ms']):,} ms, at crash {longest['crash']}, "
                  f"{longest['panic_utc']} UTC.", by_the_hour(held, draws[0]["named"])]
    if draws:
        wrong = [str(one["crash"]) for one in draws if beacon.wrong(one)]
        parts.append(f"Of the numbers of the beacon that came, the longest wait was {max(one['came'] - one['due'] for one in draws):.2f} s after one was due, and "
                     f"{sum(one['missed'] for one in draws)} questions had no answer. {len(draws):,} draws, " + (f"wrong: crash {', '.join(wrong)}" if wrong else "none wrong") + ".")
    print("\n\n".join(parts))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(Path(sys.argv[1]))
