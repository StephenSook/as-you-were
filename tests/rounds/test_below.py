# SPDX-License-Identifier: Apache-2.0
"""What below.py makes of the raw output."""
import io
import json
from pathlib import Path
import tarfile

import pytest

import below

RECORDED = Path(__file__).resolve().parents[2] / "results/traps-below"
STOP = 'round: stop {"me":"1","sent":2,"got":2}\n'


def line(number, missed, up):
    return f"1798135730767275368 n={number} me=1 bad_traps={missed} bad_blocks=0 up={up}\n"


def packed(folder, name, lines, console=STOP):
    with tarfile.open(folder / name, "w:xz") as archive:
        for file, text in (("far.txt", "".join(lines)), ("console.txt", console)):
            member = tarfile.TarInfo(f"a-round/{file}")
            member.size = len(text)
            archive.addfile(member, io.BytesIO(text.encode()))
    return folder / name


@pytest.mark.parametrize("missed, says", [
    ((0, 0, 0, 0), (0, None)),
    ((0, 0, 0, 1), (0, 250)),
    # What was missed before the crash is not missed again after it.
    ((0, 1, 1, 1), (1, None)),
    ((1, 1, 1, 2), (1, 250)),
])
def test_what_is_missed_after_the_crash_is_told_from_before(tmp_path, missed, says):
    ups = (0, 10_000_000, 900_000_000, 1_150_000_000)
    file = packed(tmp_path, "loose-1.tar.xz", [line(at + 1, *of) for at, of in enumerate(zip(missed, ups))])
    assert below.crashed(file) == says


def test_a_round_that_did_not_go_on_is_refused(tmp_path):
    file = packed(tmp_path, "loose-1.tar.xz", [line(1, 0, 0), line(2, 0, 1)])
    with pytest.raises(ValueError, match="nothing after its crash"):
        below.crashed(file)


def test_the_facts_are_what_was_counted(tmp_path, capsys):
    for how, missed in (("free", 3), ("apart", 0), ("mixed", 5)):
        lines = ["begin " + json.dumps({"processors": 1, "turns": 9})]
        lines += ["lost " + json.dumps({"processor": 0, "kind": "busy", "turn": turn, "lost": 1, "of": 91}) for turn in range(missed)]
        lines += ["end " + json.dumps({"processor": 0, "kind": kind, "turns": 9, "with_loss": missed if kind == "busy" else 0})
                  for kind in ("busy", "quiet")]
        (tmp_path / f"{how}-1-2").mkdir()
        (tmp_path / f"{how}-1-2" / "traps.txt").write_text("\n".join(lines))
    after = tmp_path / "after-a-crash"
    after.mkdir()
    for how, missed in (("apart", 0), ("loose", 1)):
        packed(after, f"{how}-1.tar.xz", [line(1, 0, 0), line(2, 0, 1), line(3, 0, 900_000_000), line(4, missed, 1_150_000_000)])
        (after / f"{how}.txt").write_text(f"tree {how} of a build\n")
    below.count(tmp_path)
    facts = [json.loads(said[5:]) for said in capsys.readouterr().out.splitlines() if said.startswith("FACT ")]
    assert {fact["id"]: (fact["value"], fact["n"]) for fact in facts} == {
        "traps-below-loose": (3, 9), "traps-below-mixed": (5, 9), "traps-apart-after-a-crash": (1, 1),
        "traps-loose-after-a-crash": (1, 1), "traps-loose-after-a-crash-latest": (250, 1)}
    assert {fact["commit"] for fact in facts} == {"none, virtax 0.1.19 as published", "tree apart", "tree loose"}


def test_a_folder_without_runs_is_refused(tmp_path):
    with pytest.raises(ValueError, match="no run"):
        below.count(tmp_path)


def test_the_recorded_rounds_are_counted_again(capsys):
    """Those with a crash are packed, so nothing else reads them."""
    assert len(list(RECORDED.glob("after-a-crash/*.tar.xz"))) == 13
    below.count(RECORDED)
    assert capsys.readouterr().out == (RECORDED / "count.txt").read_text()
