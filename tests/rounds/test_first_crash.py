# SPDX-License-Identifier: Apache-2.0
"""The tables of results/first-crash are what the raw files say, and so is the first one in docs/NUMBERS.md."""
import json
from pathlib import Path
import re

import pytest

import first_crash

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


def test_the_later_crashes_of_the_same_server():
    page = (ROOT / "results/first-crash/README.md").read_text(encoding="utf-8")
    assert first_crash.table() in page
    assert (ROOT / "results/first-crash/facts.txt").read_text(encoding="utf-8") == first_crash.facts()


def test_each_time_of_the_real_server_is_one_of_six():
    times = first_crash.real()
    assert len(times) == 6
    for series in ("rented-2", "rented-3"):
        # The table there adds up to the silence, with the caller's own two parts beside those of the server.
        said = (ROOT / "results" / series / "two-seconds.txt").read_text(encoding="utf-8")
        for name in (name for name in times if name.startswith(series)):
            stop, answer = (json.loads(re.search(rf'^FACT (.*"{name}-within-{part}".*)$', said, re.M)[1]) for part in ("stop", "answer"))
            whole = int(re.search(rf'"{series}-silence-{name[len(series) + 1:]}", "value": (\d+)', (
                ROOT / "results" / series / "again.txt").read_text(encoding="utf-8"))[1])
            assert stop["value"] + times[name] + answer["worst"] == whole == stop["worst"] + times[name] + answer["value"]


def test_the_older_trials_that_speak_against_it():
    trials = dict(re.findall(r"^([eg]-[12]) +PASS crash_survived +\d+ +\d+ +(\d+) ms$",
                             (ROOT / "results/vx/README.txt").read_text(encoding="utf-8"), re.M))
    page = (ROOT / "results/first-crash/README.md").read_text(encoding="utf-8")
    for one, two in (("e-1", "e-2"), ("g-1", "g-2")):
        assert int(trials[one]) < int(trials[two])
        assert f"{int(trials[two]):,} ms in {two} after {int(trials[one]):,} ms in {one}" in page


def planted(monkeypatch, name, before, after):
    """The files as they are, but for one place in one of them."""
    has = first_crash.has

    def changed(asked):
        text = has(asked)
        if asked != name:
            return text
        assert text.count(before) == 1, name
        return text.replace(before, after)
    monkeypatch.setattr(first_crash, "has", changed)


def fact(name):
    return next(one for one in map(json.loads, re.findall(r"^FACT (.*)$", first_crash.facts(), re.M)) if one["id"] == name)


def test_a_later_crash_that_took_longer_is_seen(monkeypatch):
    assert fact("first-crash-longest")["value"] == 3
    planted(monkeypatch, "three-disks/three-disks-3/rounds.jsonl", '"silence_ms":1733', '"silence_ms":2939')
    longest = fact("first-crash-longest")
    assert (longest["value"], longest["n"]) == (2, 3)


def test_a_server_that_had_crashed_before_has_no_first_crash_here(monkeypatch):
    assert first_crash.hundred("silent_ms")[0] == [[2937]]
    line, = (ROOT / "results/hundred/hundred-1-control-network/panics.txt").read_text(encoding="utf-8").splitlines()
    planted(monkeypatch, "hundred/hundred-1-control-network/panics.txt", line, line[:-1] + "B")
    # Then B is the one that had crashed. A had too, in the other control.
    assert first_crash.hundred("silent_ms")[0] == []


@pytest.mark.parametrize("name, before, after", [
    ("hundred/orders.txt", "In the same start of the servers come two controls", "Before them come two controls"),
    ("three-disks/orders.txt", "It is made new", "It is used"),
    ("three-disks/README.md", "all three ran in one QEMU process", "each ran in a QEMU process of its own"),
    ("rented-3/README.md", "The server had been restarted before each round", "The server ran on between the rounds"),
])
def test_a_page_that_no_longer_says_it(monkeypatch, name, before, after):
    planted(monkeypatch, name, before, after)
    with pytest.raises(SystemExit, match="does not say"):
        first_crash.facts()


def test_three_crashes_of_two_servers_are_no_series(monkeypatch):
    planted(monkeypatch, "first-crash/second/memory.txt", "-- qemu 831996 began 07:07:05, planted crashes in it until now: 1",
            "-- qemu 831997 began 07:07:05, planted crashes in it until now: 1")
    with pytest.raises(SystemExit, match="is not crash 2 of one QEMU"):
        first_crash.uncounted()
