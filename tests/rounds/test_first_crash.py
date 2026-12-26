# SPDX-License-Identifier: Apache-2.0
"""The table of results/first-crash is what its raw files say, there and in docs/NUMBERS.md."""
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[2]
FOLDERS = ("first-crash/first", "first-crash/second", "resized", "first-crash/first-again")
PLACES = ("first", "second", "third", "first of another one")


def step(text, what):
    return int(re.search(rf"^ *(\d+) ms {what}", text, re.M)[1])


def row(folder, place):
    def has(name):
        return (ROOT / "results" / folder / name).read_text(encoding="utf-8")

    memory, steps = has("memory.txt"), has("steps.txt")
    crashes = [int(count) for count in re.findall(r"planted crashes in it until now: (\d+)", memory)]
    assert crashes == [("first", "second", "third").index(place.split()[0]) + n for n in (0, 1)], folder
    free, = re.findall(r"^-- before .*MemFree: (\d+) MiB", memory, re.M)
    before, after = (int(kib) for kib in re.findall(r"qemu Rss: (\d+) kB", memory))
    if folder == "resized":
        said = re.findall(r"^machine-\d: .* silent for (\d+) ms", has("README.md"), re.M)
        silence = " and ".join(f"{int(ms) / 1000:.3f}" for ms in said) + " s"
    else:
        silent = json.loads(has("told.json").splitlines()[-1])["silence_s"]
        assert f"\nthe caller heard nothing for {silent} s\nPASS " in has("verdict-in.txt")
        silence = f"{silent:.3f} s"
    network = step(steps, "the network is there") - step(steps, "the storage server is started")
    return (f"| {place} | {int(free) / 1024:.0f} GiB | {silence} | {step(steps, 'the worker is told of 2 machines'):,} ms | "
            f"{network:,} ms | {(after - before) / 1024:,.0f} MiB |")


def test_the_table_is_what_the_files_say():
    rows = [row(*both) for both in zip(FOLDERS, PLACES)]
    print("\n".join(rows))
    for page in ("results/first-crash/README.md", "docs/NUMBERS.md"):
        lines = [line.split(" <!--")[0] for line in (ROOT / page).read_text(encoding="utf-8").splitlines()]
        assert [line for line in lines if line in rows] == rows, page
