# SPDX-License-Identifier: Apache-2.0
"""The counted rounds of results/commit, judged again from their files, and what the page and the plan say of them."""
import gzip
import hashlib
import json
from pathlib import Path
import random
import re
import shutil

import pytest

import commit_sum
from commit_sum import commit_judge
import commit_keys

RECORDED = Path(__file__).resolve().parents[2] / "results/commit"
OURS, PLAIN = RECORDED / "ours", RECORDED / "plain"
# What is asked of the connections after the crash, and the answer of the judge that stands on it.
AFTER = {("one", "row after"): "connection", ("one", "who after"): "connection", ("two", "who after"): "open one",
         ("two", "commit"): "open one", ("a new one", "opened"): "open one"}


@pytest.fixture(scope="module")
def text():
    return commit_sum.summary(RECORDED)


@pytest.fixture(scope="module")
def plan():
    return (RECORDED / "PLAN.md").read_text()


def test_the_summary_is_what_the_files_say(text):
    assert (RECORDED / "summary.txt").read_text() == text


def test_every_counted_round_ended_as_the_plan_says():
    for folder, kind, rounds in (OURS, "ours", 20), (PLAIN, "plain", 5):
        told, found, _ = commit_judge.series(folder)
        assert (told["kind"], told["rounds"], told["seed"], told["skip"]) == (kind, rounds, 26, 0)
        assert found == [dict(zip(commit_judge.ASKED, commit_judge.EXPECTED[kind]))] * rounds
        assert len([path for path in folder.iterdir() if path.is_dir()]) == rounds


def test_the_page_has_the_counted_numbers(text):
    facts = {row["id"]: row for row in (json.loads(line[5:]) for line in text.splitlines() if line.startswith("FACT "))}
    page = (RECORDED / "README.md").read_text()
    rows = [line for line in page.splitlines() if " rounds | " in line]
    for kind, row in zip(commit_sum.COUNTED, rows, strict=True):
        four = [facts[f"commit-{kind}-{name.replace(' ', '-')}"] for name in commit_judge.ASKED]
        assert re.findall(r"\d+ of \d+", row) == [f"{fact['value']} of {fact['n']}" for fact in four]
    assert f"came at most {facts['commit-ours-order-ms']['value']} ms after" in page
    assert f"its row again {facts['commit-ours-back-s']['value']} s after the order at the longest" in page


def packed(path):
    return gzip.decompress(path.read_bytes()).decode(errors="replace")


def test_what_the_page_says_of_the_moment_of_the_crash():
    page, after, panics = (RECORDED / "README.md").read_text(), {"kept_ns": [], "panic_ns": []}, []
    rounds = [OURS / str(n) for n in range(1, 21)] + [PLAIN / str(n) for n in range(1, 6)]
    for folder in rounds:
        times = json.loads((folder / "times.json").read_text())
        for name, found in after.items():
            found.append((times[name] - times["answer_ns"]) / commit_sum.MS)
        panics += re.findall(r"Kernel panic - .*", packed(folder / "console.txt.gz"))
    kept, panic = (f"{min(found):.1f} to {max(found):.1f} ms after the answer" for found in after.values())
    early = [json.loads(path.read_text()) for name in ("early", "early-2") for path in (RECORDED / "before" / name).glob("*/times.json")]
    window = [(times["kept_ns"] - times["answer_ns"]) / commit_sum.MS for times in early]
    assert len(window) == 10 and f"this time was {min(window):.1f} to {max(window):.1f} ms, and it brought no row onto the drive" in page
    assert f"The drive was put aside {kept}." in page and f"The panic stood on the server's console {panic}," in page
    assert {line.strip() for line in panics} == {"Kernel panic - not syncing: NMI: Not continuing"} and len(panics) == len(rounds)


def test_with_virtax_alone_the_whole_table_was_gone_and_it_was_young():
    ages = []
    for n in range(1, 6):
        assert 'ERROR:  relation "confirmed" does not exist' in packed(PLAIN / str(n) / "postgres.txt.gz")
        lines = [json.loads(line) for line in (PLAIN / str(n) / "clients.jsonl").read_text().splitlines()]
        begun, = [line["t_ns"] for line in lines if (line["client"], line["what"]) == ("the server", "boot")]  # Then come the tables.
        ages.append((json.loads((PLAIN / str(n) / "times.json").read_text())["answer_ns"] - begun) / commit_sum.MS / 1000)
    assert max(ages) < 4 and "were less than 4 s old at the crash" in (RECORDED / "README.md").read_text()


def test_the_page_names_each_series_whose_end_code_is_another_today():
    ends = dict(re.findall(r"^[\d:]{8} (\S+) ended with (\d)$", (RECORDED / "order.txt").read_text(), re.M))
    assert set(ends) == set(commit_sum.played(RECORDED))
    others = []
    for name, end in ends.items():
        told, found, _ = commit_judge.series(RECORDED / name if name in commit_sum.COUNTED else RECORDED / "before" / name)
        good = found == [dict(zip(commit_judge.ASKED, commit_judge.EXPECTED[told["kind"]]))] * told["rounds"]
        others += [name] * (good != (end == "0"))
    assert others == ["try-ours-2", "early", "try-plain"]
    assert "For `try-ours-2`, `early` and `try-plain` that code says the opposite of the table." in (RECORDED / "README.md").read_text()


def test_it_was_played_as_the_plan_had_fixed_it(plan):
    order = commit_sum.played(RECORDED)
    ours, plain = order["ours"], order["plain"]
    assert ours["builds"] == plain["builds"] == 0 and ours["tests"] == plain["tests"] and ours["at"] < plain["at"]
    # Today's judge is the one of the plan and two lines more: a round that is played now has to have been searched for keys.
    judge = Path(commit_judge.__file__).read_bytes()
    for line in b"import commit_keys\n", b"    commit_keys.searched(folder)\n":
        assert judge.count(line) == 1
        judge = judge.replace(line, b"")
    assert f"`{hashlib.sha256(judge).hexdigest()}`" in plan
    build, = {json.loads((OURS / "series.json").read_text())["build"]}
    assert build in plan and json.loads((PLAIN / "series.json").read_text())["build"] is None
    # The time for which the transaction was open before each COMMIT, drawn from the seed.
    draw = random.Random(26)
    drawn = [draw.uniform(0.2, 5) for _ in range(20)]
    listed = [float(number) for number in re.findall(r"\d\.\d", plan[plan.index("For the 20 rounds that is"):plan.index(" s. `plain` has")])]
    assert listed == [round(pause, 1) for pause in drawn]
    for folder, rounds in (OURS, 20), (PLAIN, 5):
        assert [json.loads((folder / str(n) / "times.json").read_text())["pause_s"] for n in range(1, rounds + 1)] == [
            round(pause, 3) for pause in drawn[:rounds]]


def test_only_these_series_are_taken_without_a_search_for_keys(tmp_path):
    """They were played before the loop searched each round, and the page says what was searched afterwards."""
    played = [OURS, PLAIN, *(RECORDED / "before").iterdir()]
    assert {hashlib.sha256((folder / "1/times.json").read_bytes()).hexdigest() for folder in played} == commit_keys.BEFORE
    assert len(commit_keys.BEFORE) == 11 and not list(RECORDED.rglob(commit_keys.SCAN))
    folder = Path(shutil.copytree(PLAIN, tmp_path / "plain"))
    assert len(commit_judge.series(folder)[1]) == 5
    times = folder / "1/times.json"
    times.write_text(times.read_text() + "\n")
    with pytest.raises(ValueError, match="round 1: "):
        commit_judge.series(folder)


def test_the_series_before_are_all_there_and_none_is_counted(text):
    before = {path.name for path in (RECORDED / "before").iterdir()}
    order = commit_sum.played(RECORDED)
    assert before | set(commit_sum.COUNTED) == set(order) and len(before) == 9
    assert all(f"{name}, NOT counted: " in text for name in before)
    drives = [commit_judge.series(RECORDED / "before" / name)[1] for name in ("early", "early-2")]
    assert [round_["drive"] for found in drives for round_ in found] == [False] * 10


def test_an_early_answer_in_a_counted_round_is_refused(tmp_path):
    """Each question of after the crash is put 10 ms after the order, one at a time, in a copy of each round of ours. Then all that came
    later is taken away but the first answer."""
    refused = 0
    for n in range(1, 21):
        folder = Path(shutil.copytree(OURS / str(n), tmp_path / str(n)))
        path, order = folder / "clients.jsonl", json.loads((folder / "times.json").read_text())["ordered_ns"]
        lines = [json.loads(line) for line in path.read_text().splitlines()]
        before = json.loads(json.dumps(next(line for line in lines if line["what"] == "rows before")))["said"]
        rows = [] if before == ["none"] else before

        def said(changed):
            path.write_text("".join(json.dumps(line) + "\n" for line in changed))
            return commit_judge.Round(folder, "ours", rows).answers()

        def early(line):
            return dict(line, sent_ns=order + 10 * commit_sum.MS, t_ns=order + 20 * commit_sum.MS)
        assert all(said(lines).values())
        for asked, answer in AFTER.items():
            one, = [line for line in lines if (line["client"], line["what"]) == asked]
            assert said([early(line) if line is one else line for line in lines]) == {name: name != answer for name in commit_judge.ASKED}
            refused += 1
        first = next(line for line in lines if (line["client"], line["what"]) == ("one", "row after"))
        left = said([early(line) if line is first else line for line in lines if line["sent_ns"] < order or line is first])
        assert not any(left[name] for name in ("connection", "open one", "drive"))
    assert refused == 100
