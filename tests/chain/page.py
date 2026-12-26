#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The tables of a played row for its page, from what chain.py wrote down (rounds.jsonl, looks/).

    page.py <folder>"""
import json
from pathlib import Path
import statistics
import sys

sys.path[:0] = [str(Path(__file__).resolve().parents[1] / name) for name in ("hundred", "rounds/next")]
from count import read  # noqa: E402
import whole  # noqa: E402


def table(heads, rows):
    return "\n".join(["| " + " | ".join(heads) + " |", "|---" * len(heads) + "|", *("| " + " | ".join(row) + " |" for row in rows)])


def names(left):
    """What stays away by the words for it, the largest first, in MiB."""
    held = {}
    for one in left:
        held[one["why"]] = held.get(one["why"], 0) + one["bytes"] / whole.MIB
    return sorted(held.items(), key=lambda one: -one[1])


def page(folder):
    rounds = [json.loads(line) for line in read(folder, "rounds.jsonl").splitlines()]
    first = json.loads((folder / "looks/0.json").read_text())
    had = whole.size(whole.every(first)) / whole.MIB

    def spread(name, values):
        return name, *(f"{int(one + 0.5):,}" for one in (min(values), statistics.median(values), max(values)))
    after = [one["after_panic_ms"] for one in rounds]
    return "\n\n".join([
        f"Before the first crash the server had {had:,.0f} MiB, the place of the second Linux with it, and {first['processors']} processors.",
        table(["crash", "at, UTC", "processor", "asks: silence, ms", "listens: silence, ms", "protected again after, s", "processors", "stays away, MiB", "whole"],
              [[str(one["crash"]), one["panic_utc"][:8], f"{one['processor']} of {one['of']}", f"{one['silent_ms']:,}", f"{one['listener_silent_ms']:,}",
                f"{one['after_panic_ms']['protected'] / 1000:.1f}", str(one["processors"]), "not known" if one["away_mib"] is None else f"{one['away_mib']:,.0f}",
                "no: " + "; ".join(one["wrong"]) if one["wrong"] else "yes"] for one in rounds]),
        table(["From the panic, in ms", "least", "middle", "most"], [
            spread("to an answer of the machine", [one["answers"] for one in after]),
            spread("to a server that calls itself protected again", [one["protected"] for one in after]),
            spread("to a server that the cluster has again, with the machine on it", [one["in_cluster"] for one in after])]),
        table(["What stays away after the last crash", "MiB"], [[why, f"{mib:,.0f}"] for why, mib in names(rounds[-1]["left"] or [])]),
        f"A crash came at most {max(one['late_s'] for one in rounds):.1f} s after its time. "
        f"The load of the computer was {min(one['load'][0] for one in rounds):.1f} to {max(one['load'][0] for one in rounds):.1f}."])


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    print(page(Path(sys.argv[1])))
