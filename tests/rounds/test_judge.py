"""What plain.py says of a round with our build. The raw files are those of a real round, and each test changes one thing in them."""
import hashlib
import json
from pathlib import Path
import shutil
import sys

import pytest

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import plain  # noqa: E402

OURS = HERE / "recorded/ours-365fe78ab"


def lines(folder, name):
    return [json.loads(line) for line in (folder / name).read_text().splitlines()]


def changed(folder, how):
    """A copy of the round in which how(meta, old, new) has changed something, with new sums."""
    copy = folder / "round"
    shutil.copytree(OURS, copy)
    meta, old, new = json.loads((copy / "meta.json").read_text()), lines(copy, "caller.jsonl"), lines(copy, "after.jsonl")
    how(meta, old, new)
    (copy / "meta.json").write_text(json.dumps(meta))
    for name, said in (("caller.jsonl", old), ("after.jsonl", new)):
        (copy / name).write_text("".join(json.dumps(x) + "\n" for x in said))
    names = [line.split("  ")[1] for line in (copy / "SHA256SUMS").read_text().splitlines()]
    (copy / "SHA256SUMS").write_text("".join(f"{hashlib.sha256((copy / x).read_bytes()).hexdigest()}  {x}\n" for x in names))
    return copy


def late(meta, old):
    return [x["answer"] for x in old if "answer" in x and x["ns"] > meta["second_boot_seen_ns"]]


def unanswered(folder):
    """The same crash, and no answer after it for 300 seconds."""
    def how(meta, old, new):
        crash = meta["crash_ns"]
        del old[next(i for i, x in enumerate(old) if x["ns"] > crash):]
        new[:] = [{"ns": crash + 2 * 10**9, "asked": {"q": 1}}, {"ns": crash + 303 * 10**9, "end": "TimeoutError: timed out"}]
        kept = {"broke_off": "no new connection was answered", "unanswered": 300, **{name: meta[name] for name in ("ours", "crash_ns", "value")}}
        meta.clear()
        meta.update(kept)
    return changed(folder, how)


def test_the_round_as_it_was():
    code, word, said, shown = plain.judge(OURS, {})
    assert (code, word) == (0, "carried on") and "51 of these before the longest wait" in said, said
    assert (shown["connection"], shown["boot"], shown["value"]) == ("kept", "same", "kept")


def wrong_boot(meta, old, new):
    late(meta, old)[-1]["boot"] = meta["second_boot"]


def went_back(meta, old, new):
    for answer in late(meta, old):
        answer["count"] -= 3


def other_value(meta, old, new):
    late(meta, old)[0]["proof"] = "0" * 64


def fresh_machine(meta, old, new):
    new[-2]["answer"].update(boot=meta["second_boot"], count=1, proof=None)


def once_more(meta, old, new):
    meta["server_boot_after"] = "00000000-0000-4000-8000-000000000000"


def cut(meta, old, new):
    old[-1]["end"] = "ConnectionResetError: Connection reset by peer"


@pytest.mark.parametrize("how,why", [
    (wrong_boot, "not one machine"), (went_back, "did not count each question once"), (other_value, "a wrong answer"),
    (fresh_machine, "boot id different, value gone"), (once_more, "started once more"), (cut, "connection reset")])
def test_what_is_wrong_after_the_crash_is_a_loss_and_no_gap_in_the_record(tmp_path, how, why):
    code, word, said, shown = plain.judge(changed(tmp_path, how), {})
    assert (code, word) == (1, "did not carry on") and why in said and said.startswith("LOST") and shown, said


def test_no_answer_at_all_is_a_loss(tmp_path):
    code, word, said, shown = plain.judge(unanswered(tmp_path), {})
    assert (code, word) == (1, "did not carry on") and "no new connection was answered for 303 s" in said, said


def same_linux(meta, old, new):
    meta["second_boot"] = meta["server_boot_after"] = meta["server_boot_before"]


def by_whom(unit):
    def how(meta, old, new):
        meta["ours"]["armed_by"] = unit
    return how


def test_who_made_the_second_linux_ready_is_said_and_two_ways_are_two_counts(tmp_path, capsys):
    """The round here is from before this was written down, and then it was always a unit of the test."""
    itself = changed(tmp_path, by_whom("/run/systemd/generator/raise-arm.service"))
    for folder, way in ((OURS, "a unit of the test"), (itself, "what its installer put there")):
        assert plain.judge(folder, {})[2].endswith(f"our build of commit 365fe78ab60e, armed by {way}")
        assert plain.check([folder]) == 0
        assert f"\n1 rounds with our build of commit 365fe78ab60e, armed by {way}: 1 carried on" in capsys.readouterr().out


def too_few(meta, old, new):
    meta["second_boot_seen_ns"] = old[-20]["ns"]


def before_the_crash(meta, old, new):
    old[21]["answer"]["count"] += 1


def makers_build(meta, old, new):
    meta["virtax"] = meta["virtax"].replace("+ayw." + meta["ours"]["commit"][:12], "")


@pytest.mark.parametrize("how,why", [
    (same_linux, "after another Linux was seen"), (too_few, "answers on the old connection after another Linux"),
    (before_the_crash, "did not count each question once"), (makers_build, "it was not our build"),
    (by_whom("/run/systemd/system/raise-arm.service"), "a unit that is not known here: /run/systemd/system/raise-arm.service")])
def test_a_record_that_does_not_show_it_counts_for_nothing(tmp_path, how, why):
    code, word, said, _ = plain.judge(changed(tmp_path, how), {})
    assert (code, word) == (2, "incomplete") and why in said, said


def silent(answered_until):
    """The last answers before the order come a second before it. The panic was on the console only after so many of the later ones."""
    def how(meta, old, new):
        order = meta["crash_ns"]
        for x in old:
            if order - 10**9 < x["ns"] < order:
                x["ns"] = order - 10**9
        if answered_until is not None:
            meta["panic_after_ns"] = [order, *(x["ns"] for x in old if "answer" in x and x["ns"] > order)][answered_until] + 1
    return how


def test_a_slow_connection_that_answers_between_the_order_and_the_panic_was_alive(tmp_path):
    code, word, said, _ = plain.judge(changed(tmp_path, silent(1)), {})
    assert (code, word) == (0, "carried on"), said


@pytest.mark.parametrize("answered_until", [0, None], ids=["only after the panic", "nobody knows when the panic was"])
def test_a_connection_that_was_silent_before_the_order_shows_nothing(tmp_path, answered_until):
    code, word, said, _ = plain.judge(changed(tmp_path, silent(answered_until)), {})
    assert (code, word) == (2, "incomplete") and said.endswith(": no answer shortly before the crash"), said
