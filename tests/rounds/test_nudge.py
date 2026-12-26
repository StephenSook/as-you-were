# SPDX-License-Identifier: Apache-2.0
"""results/nudge: both answers come out of the raw files again, and the page says what they say."""
import json
from pathlib import Path
import re
import subprocess
import sys
import tarfile

import pytest

RECORDED = Path(__file__).resolve().parents[2] / "results" / "nudge"
SIX, TWELVE, SECOND = ([f"{turn}{number}" for number in range(1, most + 1)] for turn, most in (("n", 6), ("n", 12), ("v", 6)))


@pytest.fixture(scope="module")
def rounds(tmp_path_factory):
    at = tmp_path_factory.mktemp("turns")
    for turn in ("first-turn", "second-turn"):
        with tarfile.open(RECORDED / f"{turn}.tar.xz") as packed:
            packed.extractall(at, filter="data")
    return at


def ask(rounds, program, *words):
    # The folder of the tests has a judge.py of its own, so these two run by themselves.
    return subprocess.run([sys.executable, "-B", str(RECORDED / program), *words], cwd=rounds, capture_output=True, text=True)


def test_both_answers_come_out_again(rounds):
    six, twelve = (ask(rounds, "judge.py", "table", *names).stdout for names in (SIX, TWELVE))
    assert f"{six}\n{twelve}" == (RECORDED / "first-turn.txt").read_text(encoding="utf-8")
    assert six.count(" 0 open: cannot show a gain") == 5
    said = ask(rounds, "answer.py", "say", *SECOND).stdout
    assert said == (RECORDED / "second-turn.txt").read_text(encoding="utf-8")
    assert said.splitlines()[-1].startswith("NOT SHOWN: ")


def test_the_page_says_what_the_files_say():
    page = (RECORDED / "README.md").read_text(encoding="utf-8")
    *said, answer = (RECORDED / "second-turn.txt").read_text(encoding="utf-8").splitlines()
    rows = []
    for line in said:
        name, switch, away = re.match(r"(v\d) +(on|off) +away ([\d.]+) s", line).groups()
        middle, = re.findall(r"middle of the stuck ([\d.]+) s", line)
        rows.append(f"| `{name}` | {switch} | {away} s | {line.count(' STUCK ')} | {middle} s |")
    assert re.findall(r"^\| `v\d` .*$", page, re.M) == rows and len(rows) == 6
    off, on = re.findall(r"([\d.]+ to [\d.]+) s in 3", answer)
    assert f"{off} s without it, {on} s with it" in page
    twelve = (RECORDED / "first-turn.txt").read_text(encoding="utf-8").splitlines()[-1]
    off, on = (json.loads(some) for some in re.findall(r"\[[\d, ]+\]", twelve))
    assert len(off) == len(on) == 6
    assert f"{off[0]} to {off[-1]:,} ms without the program, and {on[0]} to {on[-1]} ms with it" in page


def test_no_crash_did_harm(rounds):
    folders = sorted(path.name for path in rounds.iterdir())
    assert len(folders) == 23 and f"in all {len(folders)} crashes" in (RECORDED / "README.md").read_text(encoding="utf-8")
    for name in folders:
        done = ask(rounds, "judge.py", name)
        wrong = re.findall(r"^  WRONG: (.*)$", done.stdout, re.M)
        # The first two trials had nothing on its way through nginx, and the page says so.
        early = ["nginx had no question on its way while the machine was away"] if name in ("try-off", "try-tell") else []
        assert (wrong, done.returncode) == (early, int(bool(early))), name


@pytest.mark.parametrize("name", SECOND)
def test_who_was_stuck_does_not_hang_on_the_end_of_the_round(rounds, tmp_path, name):
    def stuck(at):
        done = ask(at, "answer.py", "stuck", name)
        assert done.returncode == 0, done.stderr
        return re.findall(r"\d+ ms (STUCK|not)", done.stdout)

    whole, cut = rounds / name, tmp_path / name
    cut.mkdir()
    for file in whole.iterdir():
        (cut / file.name).write_bytes(file.read_bytes())
    told = json.loads((whole / "told.json").read_text(encoding="utf-8"))
    begun = int(re.search(r"(\d+) ms the worker is told of", (whole / "steps.txt").read_text(encoding="utf-8"))[1])
    told["back"] += 0.4
    for end in told["ends"]:
        end["waits"] = end["waits"][:1]
    (cut / "told.json").write_text(json.dumps(told), encoding="utf-8")
    lines = (whole / "packets.jsonl").read_text(encoding="utf-8").splitlines(keepends=True)
    before = [line for line in lines if json.loads(line)["at"] <= told["dead"] + begun / 1000]
    assert 0 < len(before) < len(lines)
    (cut / "packets.jsonl").write_text("".join(before), encoding="utf-8")
    assert len(stuck(rounds)) == 5 and stuck(tmp_path) == stuck(rounds)
