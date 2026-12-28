#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The table of results/virtax-suite/README.md, from the raw files alone.

  page.py <folder of the run with crashes>

For each panic: when it was, the test program that it met, how many tests had come to their end by then, how long the caller that asks
and the one that listens heard nothing, when the next test came to its end, and when the server called itself protected again."""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import judge  # noqa: E402


def main(folder):
    its = judge.Run(folder)
    rounds = [json.loads(row) for row in judge.read(folder, "rounds.jsonl").splitlines()]
    print("| panic | at, UTC | on processor | the test program that it met | tests over by then | asks: silence, ms | listens: silence, ms | next test over after, s | protected again after, s |")
    print("| ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |")
    for number, (panic, one) in enumerate(zip(its.panics, rounds), 1):
        met = next((" ".join(name) for name, runs in its.programs.items() for its_run in runs if its_run["began"] < panic < (its_run["over"] or 0)), "none")
        over = sum(at < panic for at, _, _ in its.ended)
        after = next((f"{(at - panic) / 1e9:,.1f}" for at, _, _ in its.ended if at > panic), "none")
        print(f"| {number} | {one['panic_utc'][:8]} | {one['processor']} of {one['of']} | `{met}` | {over:,} | {one['silent_ms']:,} | {one['listener_silent_ms']:,} | "
              f"{after} | {one['after_panic_ms']['protected'] / 1000:.1f} |")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(Path(sys.argv[1]))
