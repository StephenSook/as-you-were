# SPDX-License-Identifier: Apache-2.0
"""The plans of the rows whose moments a public beacon picks (results/again/beacon): are they the ones that the page names, and do they say
what the program does?"""
import hashlib
import json
import lzma
from pathlib import Path
import re
import subprocess
import sys
import time

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/chain"))
import beacon  # noqa: E402

PAGE = ROOT / "results/again/beacon"
SUMS = {name: hashlib.sha256((PAGE / name).read_bytes()).hexdigest() for name in ("third-ten-plan.txt", "day-plan.txt", "third-ten-plan-2.txt", "day-plan-2.txt", "day-plan-3.txt")}
TEXTS = {name: " ".join((PAGE / name).read_text().split()) for name in SUMS}


def test_the_page_names_every_plan_by_its_hash_and_the_day_names_the_ten():
    page = (PAGE / "README.md").read_text()
    assert dict(re.findall(r"^\| \[`(.+?)`\]\(\1\) \| ([0-9a-f]{64}) \|", page, re.M)) == SUMS
    assert SUMS["third-ten-plan.txt"] in TEXTS["day-plan.txt"] and SUMS["third-ten-plan-2.txt"] in TEXTS["day-plan-2.txt"]
    # These two were public at 21:12:18 UTC on 27 December 2026 and are not changed.
    assert SUMS["third-ten-plan.txt"].startswith("1c67f934aac2ea6c") and SUMS["day-plan.txt"].startswith("6321dabdc57dd8e8")


def test_the_second_texts_change_only_the_build_and_what_is_said_about_it():
    for old, new in (("third-ten-plan.txt", "third-ten-plan-2.txt"), ("day-plan.txt", "day-plan-2.txt")):
        assert SUMS[old] in TEXTS[new], "it says which text it takes the place of"
        before, after = ((PAGE / name).read_text().split("\n\n") for name in (old, new))
        why = [one for one in after if one.startswith("WHY THERE IS A SECOND TEXT")]
        assert len(why) == 1 and len(after) == len(before) + 1
        after.remove(why[0])
        other = {one.splitlines()[0] for one, two in zip(before, after) if one != two}
        assert other <= {before[0].splitlines()[0], "THE BUILD", "A TRIAL BEFORE", 'THE BUILD, THE PROGRAMS, "HELD" AND "WHOLE"', "2. THE TEN"}, other
        # Of the ten only the words on where the limits come from differ, and no number of the limits.
        ten = [one.split("  WHERE THE LIMITS COME FROM\n") for both in (before, after) for one in both if one.startswith("2. THE TEN")]
        assert not ten or (ten[0][0] == ten[1][0] and "each crash: silent at most 4.3 s, protected again within 13 s" in ten[0][0])
        assert not ten or re.findall(r"\b\d+(?:\.\d+)?\b(?= s| to|\n? *to)", ten[0][1]) == re.findall(r"\b\d+(?:\.\d+)?\b(?= s| to|\n? *to)", ten[1][1])


def test_the_third_text_keeps_the_rule_the_end_and_the_faults_and_binds_the_program_of_its_first_line():
    before, after = ({one.splitlines()[0]: one.strip() for one in (PAGE / name).read_text().split("\n\n")} for name in ("day-plan-2.txt", "day-plan-3.txt"))
    for same in ("THE COMMAND", "WHO PICKS THE MOMENTS", "WHAT IS A FAULT", "WHAT WE EXPECT"):
        assert before[same] == after[same], same
    guess = "The number of crashes is not planned. "
    assert [" ".join(its["WHEN IT ENDS"].split()).split(guess)[0] for its in (before, after)][0] == " ".join(after["WHEN IT ENDS"].split()).split(guess)[0]
    assert " ".join(before["WHEN IT ENDS"].split()).split("2,000. ")[1] == " ".join(after["WHEN IT ENDS"].split()).split("2,000. ")[1]
    text = TEXTS["day-plan-3.txt"]
    assert SUMS["day-plan-2.txt"] in text and SUMS["third-ten-plan-2.txt"] in text and "THIS IS THE LAST TEXT FOR THE 24 HOURS" in text
    assert "If it has not begun by 12:00 UTC on 31 December 2026, it is not played by this text" in text and "No trial of this row is played with this build." in text
    assert hashlib.sha256((ROOT / "tests/chain/hours.py").read_bytes()).hexdigest() in text
    assert "<" not in re.sub(r"<(?:server|row|folder of beacon\.py serve)>", "", text) and "0" * 40 not in text, "a blank that was not filled"


@pytest.mark.parametrize("ten, day", [("third-ten-plan.txt", "day-plan.txt"), ("third-ten-plan-2.txt", "day-plan-2.txt"), ("third-ten-plan-2.txt", "day-plan-3.txt")])
def test_the_rule_in_the_plan_is_the_one_of_the_program(ten, day):
    text = TEXTS[ten]
    least, most = beacon.LEAD + beacon.GRACE, beacon.LEAD + beacon.PERIOD - 1 + beacon.GRACE + beacon.PAUSES - 1
    for words in (f"the first round that is due {beacon.LEAD} s later or more", f"a new signed random number every {beacon.PERIOD} s", f"not there yet ({beacon.TOO_EARLY})",
                  f"divided by {beacon.PAUSES}, in seconds. It counts from {beacon.GRACE} s after", f"without its rest) divided by {beacon.PROCESSORS}",
                  f"a crash comes {least} to {most + 1} s after its round was named", f"After {beacon.WAIT} s without an answer the row ends"):
        assert words in text, words
    assert f"longest wait of {beacon.WAIT} s" in TEXTS[day]


def test_the_beacons_program_is_the_one_that_is_listed():
    listed = dict(line.split("  ", 1)[::-1] for line in (PAGE / "programs.txt").read_text().splitlines())
    for name in ("tests/chain/beacon.py", "tests/chain/chain.py", "tests/chain/chain.sh"):
        assert listed[name] == hashlib.sha256((ROOT / name).read_bytes()).hexdigest(), name


SAID = " ".join((PAGE / "README.md").read_text().split())
# The program for the tables. A later join gave it another name.
TABLES = next(name for name in ("tests/chain/row_page.py", "tests/chain/page.py") if (ROOT / name).exists())


def rows(folder, name="rounds.jsonl"):
    return [json.loads(line) for line in (folder / name).read_text().splitlines()]


def test_the_ten_kept_to_every_limit_of_their_plan():
    ten, text = rows(PAGE / "ten"), TEXTS["third-ten-plan-2.txt"]
    assert "each crash: silent at most 4.3 s, protected again within 13 s" in text and "at most 481 MiB after the first crash, at most 257 after each later one" in text
    silent, protected = [max(one["silent_ms"], one["listener_silent_ms"]) for one in ten], [one["after_panic_ms"]["protected"] for one in ten]
    assert len(ten) == 10 and max(silent) <= 4300 and max(protected) <= 13000 and ten[0]["away_mib"] <= 481 and max(one["away_mib"] for one in ten[1:]) <= 257
    assert all(not one["wrong"] and all(piece["why"] for piece in one["left"]) for one in ten) and not (PAGE / "ten/stopped.txt").exists()
    assert silent.index(max(silent)) == protected.index(max(protected)) == 0
    assert f"at most {max(silent):,} ms, at crash 1" in SAID and f"at most {max(protected) / 1000:.1f} s, at crash 1" in SAID
    assert f"| {ten[0]['away_mib']:.0f}, then {max(one['away_mib'] for one in ten[1:]):.0f} |" in SAID
    assert {one["processors"] for one in ten} == {3} and "3 of 4 from crash 1 on" in SAID
    # The older limits, which were narrower.
    assert silent[0] <= 3500 and protected[0] <= 11000 and max(silent[1:]) <= 2300 and max(protected[1:]) <= 8000


def test_three_programs_say_the_same_of_the_ten_the_control_and_the_trial():
    for name, third in (("ten", "HELD through 10"), ("trial", "HELD through 2"), ("control", "LOST panic 2,"), ("trial-day", "HELD through 29"), ("trial-day-2", "HELD through 8")):
        word = "LOST" if name == "control" else "HELD"
        own = (PAGE / name / "own-count.txt").read_text()
        assert re.findall(r"^(?:asks|listens): (HELD|LOST)", own, re.M) == [word] * 2 and (PAGE / name / "second-count.txt").read_text().splitlines()[-1] == word
        assert any(line.startswith(third) for line in lzma.open(PAGE / name / "third-count.txt.xz", "rt").read().strip().splitlines()[-2:]), name
    lines = [int(one.replace(",", "")) for one in re.findall(r"HELD: ([\d,]+) lines", (PAGE / "ten/own-count.txt").read_text())]
    assert f"None of the {sum(lines):,} lines" in SAID and "whole again after 10 of 10 crashes in a row" in (PAGE / "ten/whole.txt").read_text()


def test_each_draw_is_right_and_each_panic_came_in_its_second(capsys):
    text = (PAGE / "README.md").read_text()
    for name in ("ten", "trial", "trial-day", "trial-day-2"):
        assert beacon.check(PAGE / name / "draws.jsonl") == 0
        for draw, crash in zip(rows(PAGE / name, "draws.jsonl"), rows(PAGE / name), strict=True):
            due = time.strftime("%T", time.gmtime(draw["due"] + beacon.GRACE + draw["pause"]))
            assert crash["panic_utc"].split(".")[0] == due and draw["processor"] % crash["of"] == crash["processor"] and draw["missed"] == 0
            if name == "ten":
                assert re.search(rf"^\| {draw['crash']} \| {draw['round']} \| .* \| {draw['pause']} \| {draw['processor']} \| {due} \| {re.escape(crash['panic_utc'])}, on {crash['processor']} of {crash['of']} \|$", text, re.M)


def test_the_page_tells_the_longest_wait_and_when_each_number_was_named_and_due():
    draws, text = rows(PAGE / "ten", "draws.jsonl"), (PAGE / "README.md").read_text()
    assert f"| {max(one['came'] - one['due'] for one in draws):.2f} s after the number was due, and no question had to be repeated |" in SAID
    for one in draws:
        named, due = (time.strftime("%T", time.gmtime(one[name])) for name in ("named", "due"))
        assert one["named"] < one["due"] <= one["came"] and one["before"] == 425 and f"| {one['crash']} | {one['round']} | {named} | {due} |" in text


def test_the_table_of_the_crashes_and_the_one_of_the_loads_are_what_the_files_say():
    made = subprocess.run([sys.executable, TABLES, "results/again/beacon/ten"], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    text = (PAGE / "README.md").read_text()
    lines = [line for line in made.splitlines() if re.match(r"\| \d+ \| \d\d:", line)]
    assert len(lines) == 10 and "\n".join(lines) in text
    loads = [[cell.strip() for cell in line.strip("|").split("|")] for line in text.split("## An observation, no result")[1].split("## The trial")[0].splitlines() if line.startswith("| [")]
    # Each row of this kind that the branch has, but for the four on larger servers, and the three on two processors: the trials of the start script and the 24 hours.
    there = {file.parent.resolve() for file in PAGE.parent.rglob("own-count.txt") if (file.parent / "meta.json").exists() and "shapes" not in file.parts and not file.parent.name.startswith("trial-day") and file.parent.name != "day"}
    assert {(PAGE / re.search(r"\]\((.+?)\)", one[0])[1]).resolve() for one in loads} == there and len(loads) == 10
    for where, build, load, silence, protected in loads:
        folder = PAGE / re.search(r"\]\((.+?)\)", where)[1]
        if (folder / "rounds.jsonl").exists():
            one = rows(folder)[0]
            assert (load, silence, protected) == (f"{one['load'][0]:.1f}", f"{max(one['silent_ms'], one['listener_silent_ms']):,}", f"{one['after_panic_ms']['protected'] / 1000:.1f}"), where
        else:
            before = json.loads((folder / "meta.json").read_text())["load_before"][0]
            assert load == f"{before:.1f} before the row" and f"to {silence} ms, the middle" in (folder / "second-count.txt").read_text()
    quiet = [float(load.split()[0]) < 2 for _, _, load, _, _ in loads]
    assert all(int(silence.replace(",", "")) < 2000 if calm else int(silence.replace(",", "")) > 3000 for calm, (_, _, _, silence, _) in zip(quiet, loads))


def test_the_trials_of_the_start_script_are_told_with_their_numbers_and_are_no_row():
    text, starts = (PAGE / "README.md").read_text(), (PAGE / "starts.txt").read_text()
    for number, name in ((2, "trial-day"), (3, "trial-day-2")):
        its, cells = rows(PAGE / name), [cell.strip() for cell in re.search(rf"^\| \[`{name}`\].*$", text, re.M)[0].strip("|").split("|")]
        silent, protected = [max(one["silent_ms"], one["listener_silent_ms"]) for one in its], [one["after_panic_ms"]["protected"] for one in its]
        lines = sum(int(one.replace(",", "")) for one in re.findall(r"HELD: ([\d,]+) lines", (PAGE / name / "own-count.txt").read_text()))
        count = f"{len(its)} of {len(its)}"
        assert cells[1:] == [str(len(its)), count, count, f"{max(silent):,}", f"{max(protected) / 1000:.1f}", f"{lines:,}"] and not any(one["wrong"] for one in its)
        line = re.search(rf"^{number} .*$", starts, re.M)[0]
        written, begun, ended = re.findall(r"2026-12-28T\d\d:\d\d:\d\dZ", line)
        assert written < begun < ended and "no row of a plan" in line and f"held {count}, whole and protected again {count}" in line
        assert begun[11:19] < its[0]["panic_utc"] < its[-1]["panic_utc"] < ended[11:19]
    assert "They are no rows of a plan" in SAID


def test_the_start_has_its_line_and_its_end():
    line = next(line for line in (PAGE / "starts.txt").read_text().splitlines() if line.startswith("1 "))
    written, begun, ended = re.findall(r"2026-12-\d\dT\d\d:\d\d:\d\dZ", line)
    assert written < "2026-12-28T04:00:00Z" <= begun < ended < "2026-12-28T08:00:00Z" and "held 10 of 10, whole and protected again 10 of 10, no limit crossed" in line
    assert begun[11:19] < rows(PAGE / "ten")[0]["panic_utc"] < rows(PAGE / "ten")[-1]["panic_utc"] < ended[11:19]


def test_the_page_of_the_24_hours_says_how_they_ended_with_the_numbers_of_its_files():
    day, starts = PAGE / "day", (PAGE / "starts.txt").read_text()
    page, its, draws = (day / "README.md").read_text(), rows(day), rows(day, "draws.jsonl")
    text = " ".join(page.split())
    line = subprocess.run([sys.executable, "-I", ROOT / "tests/chain/hours.py", day], capture_output=True, text=True, check=True).stdout
    assert line.split("\n\n")[0] in page and next(one for one in line.split("\n\n") if one.startswith("| Hour")) in page
    assert [one["crash"] for one in its] == list(range(1, len(its) + 1)) and len(draws) == len(its) + 1 == 1083 and not any(one["wrong"] for one in its)
    assert "**This row was lost.**" in text.split("##")[0] and "The fault came at crash 1,083." in text and "LOST in round 1083" in (day / "stopped.txt").read_text()
    # Two of the three counts could not be made, and the page says so.
    assert re.findall(r"^(?:asks|listens): (HELD|LOST)", (day / "own-count.txt").read_text(), re.M) == ["HELD"] * 2 and "The second count could not be made without that file. The third one found no line missing and no wrong page, but it says NOT KNOWN" in text
    # The plan forbids a look into the server by hand, and there was one.
    assert "not looked into by hand while the row runs" in TEXTS["day-plan-3.txt"] and "**We broke one rule of the plan.**" in text
    # A lead is told as a lead.
    assert "https://github.com/boxd-sh/virtax/issues/2889" in text and "these files do not prove that it is what ended this row, and nothing here clears our build" in text
    # The one draw of which the service did not say beforehand that it is not there yet.
    assert [one["crash"] for one in draws if one["before"] != 425] == [156] and "For crash 156" in text and "**One draw is flawed.**" in text
    # The pauses: the list has them all, and the page those that began when a comeback was over.
    gaps = [(at, long, int(crash), float(after)) for at, long, crash, after in re.findall(r"^([\d:]{8})\.\d+ +([\d.]+)  crash (\d+), ([+-][\d.]+) s$", (day / "pauses.txt").read_text(), re.M)]
    between = [f"| {at} | {long} s | {crash:,} | {after:.0f} s |" for at, long, crash, after in gaps if after > 5]
    assert len(between) == 7 and "\n".join(between) in page and f"has all {len(gaps)} times over 2.5 seconds without a new line" in text and f"here are the {len(between)} pauses" in text
    # Each crash with a silence over 2.5 s for the one that asks is in the list too.
    assert {one["crash"] for one in its if one["silent_ms"] > 2500} == {crash for _, _, crash, after in gaps if after < 1.5 and crash <= len(its)}
    assert f"{sum(crash <= 1001 for _, _, crash, _ in gaps)} in the first 1,001 crashes, and {sum(crash > 1001 for _, _, crash, _ in gaps)} in the 82 since then" in text
    started = re.findall(r"2026-12-28T(\d\d:\d\d:\d\d)Z", re.search(r"^4 .*$", starts, re.M)[0])
    assert f"at {started[1]} UTC, and it was over at {started[2]} UTC. The build is 16489dd1d84f" in text and "THE 24 HOURS" in TEXTS["day-plan-3.txt"] and "16489dd1d84f" in TEXTS["day-plan-3.txt"]
    assert len(re.findall(r"^[0-9a-f]{64} ", (day / "LEFT-OUT.txt").read_text(), re.M)) >= 6
