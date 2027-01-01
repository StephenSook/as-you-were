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
    assert (code, word) == (0, "carried on"), said
    # In words that need no knowledge of how a round is made. Which Linux an answer came from is not said: of the 51 before the longest
    # silence here 33 came after one of 5.6 s, so already from the second Linux.
    assert ("over the open connection the machine answered 92 questions before the crash was ordered and 143 after it, "
            "with a longest silence of 7.2 s; it counted each question once; the server runs another Linux now; a new connection was answered 6.7 s after the order; our build of commit 365fe78ab60e") in said, said
    assert (shown["connection"], shown["boot"], shown["value"]) == ("kept", "same", "kept")


def test_the_round_with_virtax_alone_as_it_was():
    code, word, said, _ = plain.judge(PLAIN, {})
    assert (code, word) == (0, "lost everything"), said
    assert said.endswith("over the open connection the machine answered 86 questions before the crash was ordered and 4 after it until the server's "
                         "Linux had stopped; the server has started anew; a new connection was answered 13.5 s after the order, and there the machine counts "
                         "from 1 (it had been at 91)"), said


def test_what_is_not_there_is_not_spoken_of(tmp_path):
    """A connection that is lost has a silence without an end, and without a crash there is no Linux that stops."""
    lost = plain.judge(changed(tmp_path, cut), {})[2]
    assert "connection reset" in lost and "longest silence" not in lost, lost
    calm = plain.judge(HERE.parent.parent / "results/plain-calm", {})[2]
    assert "the server runs the same Linux as before" in calm and "had stopped" not in calm and "crash" not in calm, calm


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


PLAIN = HERE.parent.parent / "results/plain-0.1.19-1"


def uncrashed(folder, of, silent, ended="TimeoutError: no answer", answers=30, again=False, console="", asked_anew="answered"):
    """The round as it is kept when it ends before the order to crash: the last question had no answer for so many seconds."""
    copy = folder / "round"
    shutil.copytree(of, copy)
    meta, old = json.loads((copy / "meta.json").read_text()), lines(copy, "caller.jsonl")
    del old[2 * answers + 1:]
    asked = old[-1]["ns"]
    if again:
        last, q = old[-2]["answer"], answers + 1
        answer = {**last, "q": q, "count": last["count"] + 1, "proof": hashlib.sha256(f"{meta['value']} {q}".encode()).hexdigest()}
        old += [{"ns": asked + silent * 10**9, "answer": answer}, {"ns": asked + silent * 10**9 + 1, "end": "time is over"}]
    else:
        old.append({"ns": asked + silent * 10**9, "end": ended, "unconfirmed": 0})
    kept = {"broke_off": "the machine did not go on answering before the crash", "no_crash": True, "value": meta["value"], "virtax": meta["virtax"]}
    (copy / "meta.json").write_text(json.dumps({**kept, **({"ours": meta["ours"]} if "ours" in meta else {})}))
    (copy / "caller.jsonl").write_text("".join(json.dumps(x) + "\n" for x in old))
    (copy / "after.jsonl").unlink()
    (copy / "console-1.txt").write_text(console)
    (copy / "lost-2-caller.jsonl").write_text(json.dumps({"ns": asked + 200 * 10**9, "end": asked_anew}) + "\n")
    (copy / "SHA256SUMS").write_text("".join(f"{hashlib.sha256(x.read_bytes()).hexdigest()}  {x.name}\n" for x in copy.iterdir() if x.name != "SHA256SUMS"))
    return copy


@pytest.mark.parametrize("of,kind,name", [(OURS, "As You Were on virtax v", "with our build of commit 365fe78ab60e"), (PLAIN, "plain virtax v", "with virtax v0.1.19")])
def test_a_machine_that_falls_silent_without_a_crash_is_a_fault_with_both(tmp_path, capsys, of, kind, name):
    folder = uncrashed(tmp_path, of, 121, asked_anew="TimeoutError: timed out")
    code, word, said, shown = plain.judge(folder, {})
    assert (code, word, shown["planted"]) == (1, "silent without a planted crash", 0), said
    assert said.startswith(f"SILENT WITHOUT A CRASH {kind}") and "30 answers came, and then none for 121 s; no crash was ordered" in said, said
    assert "no new connection was answered either" in said and "INCOMPLETE" not in said, said
    assert plain.check([folder]) == 1
    count = capsys.readouterr().out.splitlines()[-1]
    assert count.startswith("1 rounds ") and name in count and count.endswith(", 1 silent without a planted crash"), count


@pytest.mark.parametrize("of", [OURS, PLAIN], ids=["ours", "alone"])
@pytest.mark.parametrize("how,why", [
    ({"silent": 119}, "30 answers came, the last question had none for 119 s, and the connection ended with TimeoutError: no answer"),
    ({"silent": 500, "ended": "ConnectionResetError: Connection reset by peer"}, "ended with ConnectionResetError: Connection reset by peer")])
def test_another_end_before_the_crash_is_no_verdict_and_says_what_was_there(tmp_path, of, how, why):
    code, word, said, _ = plain.judge(uncrashed(tmp_path, of, **how), {})
    assert (code, word) == (2, "incomplete") and why in said and "no crash was ordered" in said, said


def test_rounds_without_a_result_are_counted_always_and_not_spoken_of_when_there_are_none(tmp_path, capsys):
    broken = uncrashed(tmp_path / "a", PLAIN, 5)
    sick = tmp_path / "sick"
    shutil.copytree(PLAIN, sick)
    (sick / "faults.txt").write_text("[    5.0] systemd[1]: segfault at 7f9db17fffb0 ip 0 sp 0 error 46 in libc.so.6 (planted)\n")
    names = [line.split("  ")[1] for line in (sick / "SHA256SUMS").read_text().splitlines()]
    (sick / "SHA256SUMS").write_text("".join(f"{hashlib.sha256((sick / x).read_bytes()).hexdigest()}  {x}\n" for x in names))
    for folders, end, incomplete, invalid in (([PLAIN], 0, 0, 0), ([broken], 2, 1, 0), ([PLAIN, broken], 2, 1, 0), ([PLAIN, sick], 3, 0, 1), ([broken, sick, OURS], 3, 1, 1)):
        assert plain.check(folders) == end
        said = capsys.readouterr().out
        assert (said.count("INCOMPLETE round: "), said.count("INVALID sick: ")) == (incomplete, invalid), said
        count = f"{incomplete + invalid} rounds have no result, and the line of each says why: {incomplete} incomplete, {invalid} invalid"
        assert said.splitlines()[-1] == count if incomplete + invalid else "no result" not in said and "incomplete" not in said, said


def test_a_silence_that_ended_is_one_too(tmp_path):
    code, _, said, _ = plain.judge(uncrashed(tmp_path, OURS, 130, again=True), {})
    assert code == 1 and said.startswith("SILENT WITHOUT A CRASH ") and "30 answers came, and then none for 130 s, until it went on; no crash" in said and "a new connection was answered" in said, said


def test_a_panic_that_was_not_planted_is_named(tmp_path):
    code, word, said, _ = plain.judge(uncrashed(tmp_path, OURS, 121, console="Kernel panic - not syncing: Fatal exception\n"), {})
    assert (code, word) == (1, "silent without a planted crash") and said.startswith("SILENT AFTER A PANIC THAT WAS NOT PLANTED "), said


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


@pytest.mark.parametrize("panic,reply,wait,expected", [
    (3, 2.5, 125, "connection silent"), (3, 5.1, 125, "still answered"),
    (3, 2.5, 119, "119 s"), (None, 2.5, 125, "still answered"), (8, 2.5, 125, "panic_after_ns")])
def test_try_plain_silence_after_a_slow_crash_order(tmp_path, panic, reply, wait, expected):
    """Make a control from the recording. The last old reply comes before or after the panic."""
    def control(meta, old, new):
        makers_build(meta, old, new)
        del meta["ours"], meta["second_boot_seen_ns"]
        fresh_machine(meta, old, new)
        del meta["second_boot"]
        order = meta["crash_ns"]
        if panic is not None:
            meta["panic_after_ns"] = order + panic * 10**9
        last = next(i for i, x in enumerate(old) if "answer" in x and x["ns"] > order)
        old[last]["ns"] = order + int(reply * 1e9)
        old[last + 1]["ns"] = old[last]["ns"] + 50_000_000
        old[last + 2:] = [{"ns": new[-2]["ns"] + wait * 10**9, "end": "TimeoutError: no answer"}]

    code, word, said, _ = plain.judge(changed(tmp_path, control), {})
    assert expected in said, said
    assert (code, word) == ((0, "lost everything") if expected == "connection silent" else (2, "incomplete")), said


@pytest.mark.parametrize("folder,code,word,words", [
    ("later", 1, "silent later", "connection silent, boot id different, value gone"),
    ("before", 2, "incomplete", "no crash was ordered"),
    ("a-while", 1, "silent for a while later", "answered nothing from 222 s to 251 s after it\n  plain virtax v0.1.19: connection silent, boot id different, value gone")])
def test_the_red_runs_of_each_day_are_what_their_pages_say(folder, code, word, words):
    got = plain.judge(Path(__file__).resolve().parents[2] / f"results/github-daily-silent-{folder}/round", {})
    assert got[:2] == (code, word) and words in got[2], got[2]


def test_the_public_run_with_both_halves_is_what_its_page_and_the_front_page_say():
    root = Path(__file__).resolve().parents[2]
    folder = root / "results/github-both-halves"
    alone, ours = (plain.judge(folder / half, {}) for half in ("plain", "ours"))
    assert alone[:2] == (0, "lost everything") and "connection reset, boot id different, value gone" in alone[2], alone
    assert "answered 117 questions before the crash was ordered and 8 after it" in alone[2] and "answered 37.4 s after the order" in alone[2]
    assert ours[:2] == (0, "carried on") and "connection kept, boot id same, value kept" in ours[2] and "our build of commit 969a6ec05115" in ours[2], ours
    assert "answered 226 questions before the crash was ordered and 198 after it, with a longest silence of 2.8 s; it counted each question once" in ours[2]
    assert "answered 7.1 s after the order" in ours[2]
    page = (folder / "README.md").read_text(encoding="utf-8")
    for row in ("117 | 226", "8, until the server's Linux had stopped | 198, each question counted once", " | | 2.8 s", "37.4 s after the order | 7.1 s after the order", "5:07 | 4:16"):
        assert f"{row} |" in page, row
    meta, old = json.loads((folder / "ours/meta.json").read_text()), lines(folder / "ours", "caller.jsonl")
    assert 16 < (max(x["ns"] for x in old if "answer" in x) - meta["crash_ns"]) / 1e9 < 17 and "a good 16 s after the order" in page
    assert "Minutes that it took: 5:07 with virtax alone, 4:16 with our build." in (folder / "try.cast").read_text(encoding="utf-8")
    assert "5:07 minutes with virtax alone, which lost everything, and 4:16 with the build that I hand in, which carried on" in (root / "README.md").read_text(encoding="utf-8")
    numbers = (root / "docs/NUMBERS.md").read_text(encoding="utf-8")
    assert "That took 5:07 and 4:16 minutes." in numbers
    table = numbers.split("\n### What should be the same in your run, and what will differ\n")[1].split("\n## ")[0]
    for words in ("`lost everything`: ", "it was 37.4 s after the order to crash", "`carried on`: ", "It was 2.8 s in that run.", "it was 5:07 minutes with virtax alone and 4:16 with my build"):
        assert words in table, words
    assert [line.split(":")[0] for line in (folder / "refused.txt").read_text().splitlines()] == ["INCOMPLETE damaged-try", "INCOMPLETE damaged-ours"]
