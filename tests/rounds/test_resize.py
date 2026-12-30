# SPDX-License-Identifier: Apache-2.0
"""What resize.py makes of a round, on made ones: each fault has to be named. And what results/resized says of the played one."""
import copy
import ctypes
import errno
import json
from pathlib import Path
import re
from types import SimpleNamespace

import pytest

import resize

RESULTS = Path(__file__).resolve().parents[2] / "results" / "resized"
MS = 1_000_000


def look(number, pages, blocks, processors, count, added=()):
    """What a machine says after the check of that number."""
    checks = {f"checked {n}": {"0": {"pages": pages, "wrong": 0, "first": [], "blocks": blocks}} for n in range(1, number + 1)}
    return {"boot": "b", "processors": processors, "first_processors": [0], "memory_kib": 200000 * len(processors), "block_mib": 128,
            "added": {block: "online" for block in added}, "said": checks,
            "slots": {str(p): {"count": count, "on": p, "ring": "answered", "ring_wrong": 0, "lives": True} for p in processors}}


def answers(looks, processors):
    """Two ticks, then a look and a tick for each of the looks. The crash is between the looks 1 and 2."""
    said = [{}, {}] + [part for one in looks for part in (one, {})] + [{}, {}]
    rows, now = [], 5000 * MS
    for n, more in enumerate(said, 1):
        took = 1900 * MS if n == 4 else MS
        rows.append([now, now + took, {"n": n, "asked": n, "connection": 1, "start": "s", "counts": {str(p): 1000 * n for p in processors}, **more}])
        now += took + 20 * MS
    return rows


@pytest.fixture
def played(tmp_path):
    """A round in which all went well: its files, and the rows of both machines to be changed."""
    grown, beside = {"32": 90, "33": 10}, {"0": 8}
    made = {"machine-1": answers([look(n, 100, grown, [0, 1, 2], 1000 * at + 1, ("32", "33")) for n, at in ((1, 2), (2, 4))], (0, 1, 2)),
            "machine-2": answers([look(n, 8, beside, [0], 1000 * at + 1) for n, at in ((1, 2), (2, 4), (4, 6))], (0,))}
    made["machine-2"][6][2]["said"]["checked 4"]["0"] |= {"wrong": 1, "first": [[7, "names page 7"]]}
    (tmp_path / "console.txt").write_text("[ 60.0] Kernel panic - not syncing: sysrq triggered crash\n")
    (tmp_path / "key-scan.json").write_text('{"key_scan": "checked"}')

    def verdict():
        for name, rows in made.items():
            (tmp_path / f"{name}.txt").write_text("".join(f"{asked} {answered} {json.dumps(answer)}\n" for asked, answered, answer in rows))
        return resize.judge(tmp_path)

    assert verdict() == "WENT ON both machines, each with the size that it had"
    return made, verdict, tmp_path


BEFORE, AFTER = 2, 4  # where the two looks are among the rows


def set_in(*path, to):
    def change(answer):
        for key in path[:-1]:
            answer = answer[key]
        answer[path[-1]] = to
    return change


@pytest.mark.parametrize("change, said", [
    (set_in("boot", to="c"), "machine-1: another boot"),
    (set_in("start", to="t"), "machine-1: another start"),
    (set_in("connection", to=2), "machine-1: another connection"),
    (lambda answer: answer.update(n=9, asked=9), "machine-1: an answer is missing, there twice or out of order"),
    (set_in("asked", to=1), "machine-1: an answer is missing, there twice or out of order"),
    (set_in("said", "checked 2", to={}), "machine-1: not the same areas were checked"),
    (set_in("said", "checked 2", "0", "wrong", to=3), "machine-1: 3 pages are wrong, and 0 were before the crash: []"),
    (set_in("said", "checked 2", "0", "blocks", to={"32": 100}), "machine-1: its pages lie in other blocks of its memory"),
    (lambda answer: answer["slots"].pop("2"), "machine-1: a processor counts no more"),
    (set_in("slots", "2", "lives", to=False), "machine-1: processor 2 does not go on counting"),
    (set_in("slots", "2", "count", to=2001), "machine-1: processor 2 does not go on counting"),
    (set_in("slots", "2", "count", to=10 ** 9), "machine-1: processor 2 does not go on counting"),
    (set_in("slots", "2", "on", to=1), "machine-1: what counted on processor 2 counts on 1"),
    (set_in("slots", "2", "ring_wrong", to=4), "machine-1: processor 2 lost what it had written: 4 pages of its ring"),
    (set_in("processors", to=[0, 1]), "machine-1: processors is another one than before the crash"),
    (set_in("memory_kib", to=1), "machine-1: memory_kib is another one than before the crash"),
    (lambda answer: answer["added"].pop("33"), "machine-1: added is another one than before the crash"),
])
def test_each_fault_is_named(played, change, said):
    made, verdict, _ = played
    change(made["machine-1"][AFTER][2])
    assert verdict() == f"WRONG {said}"


def test_the_machine_beside_it_is_judged_too(played):
    made, verdict, _ = played
    made["machine-2"][AFTER][2]["boot"] = "c"
    assert verdict() == "WRONG machine-2: another boot"


def test_pages_that_were_wrong_before_the_crash(played):
    made, verdict, _ = played
    made["machine-1"][BEFORE][2]["said"]["checked 1"]["0"]["wrong"] = 1
    assert verdict() == "WRONG machine-1: 0 pages are wrong, and 1 were before the crash: []"


def test_a_machine_that_is_silent_for_good(played):
    made, verdict, _ = played
    del made["machine-1"][3:]
    assert verdict() == "WRONG machine-1 gave no whole answer after the crash. Its last one was number 3"


def test_a_processor_that_never_says_what_its_ring_holds(played):
    made, verdict, _ = played
    made["machine-1"][AFTER][2]["slots"]["2"]["ring"] = "asked"
    assert verdict() == "WRONG machine-1 gave no whole answer after the crash. Its last one was number 8"


@pytest.mark.parametrize("change, said", [
    (lambda made: made["machine-1"][BEFORE][2]["said"].clear(), "machine-1 was not looked at before the crash"),
    # It never had the new size, had no new memory, or did not use it.
    (lambda made: [made["machine-1"][at][2].update(processors=[0]) for at in (BEFORE, AFTER)], "the machine did not have and use its new size before the crash"),
    (lambda made: [made["machine-1"][at][2].update(added={}) for at in (BEFORE, AFTER)], "the machine did not have and use its new size before the crash"),
    (lambda made: made["machine-1"][BEFORE][2]["said"]["checked 1"]["0"].update(blocks={"0": 60, "32": 40}), "the machine did not have and use its new size before the crash"),
    (lambda made: made["machine-2"][6][2]["said"]["checked 4"]["0"].update(wrong=0, first=[]), "the bit that was changed on purpose was not found"),
    (lambda made: made["machine-2"][6][2]["said"]["checked 4"]["0"].update(first=[[8, "names page 8"]]), "the bit that was changed on purpose was not found"),
    (lambda made: made["machine-2"][6][2]["said"].pop("checked 4"), "the bit that was changed on purpose was not found"),
])
def test_a_round_that_shows_nothing(played, change, said):
    made, verdict, _ = played
    change(made)
    assert verdict() == f"INCOMPLETE {said}"


@pytest.mark.parametrize("console", ["", "Kernel panic - not syncing: Fatal exception\n",
                                     "Kernel panic - not syncing: sysrq triggered crash\n" * 2])
def test_a_crash_that_was_not_the_planted_one(played, console):
    _, verdict, folder = played
    (folder / "console.txt").write_text(console)
    assert verdict().startswith("INVALID ")


def test_an_order_for_the_size_in_the_middle_of_the_crash(played):
    """Then the size may be another one afterwards. All else has to be as before."""
    made, verdict, folder = played
    (folder / "order.txt").write_text("the order\n")
    made["machine-1"][BEFORE][2].update(processors=[0], added={})
    assert verdict() == "WENT ON both machines"
    made["machine-1"][AFTER][2]["slots"]["0"]["ring_wrong"] = 1
    assert verdict() == "WRONG machine-1: processor 0 lost what it had written: 1 pages of its ring"


def test_the_guest_is_a_program():
    text = (Path(resize.__file__).parent / "resize_guest.py").read_text(encoding="utf-8")
    compile(text, "resize_guest.py", "exec")
    assert {"look", "count", "fill", "check", "let go", "spoil"} == set(re.findall(r'case "([a-z ]+)":', text))


@pytest.mark.parametrize("says, right", [(0, True), (errno.EINVAL, True), (errno.ENOMEM, False)])
def test_the_guest_fills_its_memory_on_a_linux_without_huge_pages(says, right):
    """Such a Linux answers EINVAL to the word that asks for none. The part of the guest that fills memory runs here."""
    text = (Path(resize.__file__).parent / "resize_guest.py").read_text(encoding="utf-8")
    guest = {}
    exec(text[:text.index("def text(")] + text[text.index("def word("):text.index("# A slot for each processor")], guest)

    def madvise(*_):
        ctypes.set_errno(says)
        return -1 if says else 0
    guest["libc"] = SimpleNamespace(madvise=madvise)
    if not right:
        with pytest.raises(OSError, match="madvise"):
            guest["Area"](1)
        return
    area = guest["Area"](1)
    assert area.check() == []
    area.memory[7 * 4096 + 100] ^= 1
    assert [page for page, _ in area.check()] == [7]


@pytest.mark.parametrize("said", [{"fill failed": "OSError(22, 'madvise')"}, {}])
def test_a_machine_that_cannot_fill_its_memory_ends_the_round_before_the_crash(said, monkeypatch):
    nothing = lambda *_: None
    caller = resize.Caller(SimpleNamespace(say=nothing), "machine-1", "mch", SimpleNamespace(settimeout=nothing, setsockopt=nothing))
    monkeypatch.setattr(resize.Caller, "ask", lambda self, do, **_: {"said": said})
    monkeypatch.setattr(resize.time, "monotonic", iter(range(0, 1000, 40)).__next__)
    monkeypatch.setattr(resize.time, "sleep", lambda _: None)
    with pytest.raises(SystemExit, match="machine-1 did not fill its memory"):
        caller.fill(32)


def test_what_the_played_round_says(capsys):
    assert resize.judge(RESULTS) == "WENT ON both machines, each with the size that it had"
    assert capsys.readouterr().out in (RESULTS / "README.md").read_text(encoding="utf-8")


def test_a_wrong_page_in_the_played_round(tmp_path):
    """The control for the test above: one number in one of its answers is changed."""
    for name in ("machine-1", "machine-2"):
        rows = copy.deepcopy(resize.rows(RESULTS, name))
        if name == "machine-1":
            _, after = resize.checked(rows, 2)
            after["said"]["checked 2"]["0"]["wrong"] = 1
        (tmp_path / f"{name}.txt").write_text("".join(f"{asked} {answered} {json.dumps(answer)}\n" for asked, answered, answer in rows))
    (tmp_path / "console.txt").write_text((RESULTS / "console.txt").read_text(encoding="utf-8"), encoding="utf-8")
    assert resize.judge(tmp_path).startswith("WRONG machine-1: 1 pages are wrong")


@pytest.mark.parametrize("folder", ["after", "during"])
def test_what_the_two_later_rounds_say(folder, capsys):
    last = resize.judge(RESULTS / folder)
    assert last.startswith("WENT ON both machines")
    assert capsys.readouterr().out + last + "\n" == (RESULTS / folder / "verdict.txt").read_text(encoding="utf-8")
    silent = [f"{int(line.split('silent for ')[1].split(' ms')[0]) / 1000:.3f} s" for line in (RESULTS / folder / "verdict.txt").read_text(encoding="utf-8").splitlines() if "silent for" in line]
    assert f"| {', '.join(silent)} | [`{folder}`]({folder}/) " in (RESULTS / "README.md").read_text(encoding="utf-8")


def test_the_crash_of_during_came_0_1_s_after_the_order():
    began, answer, crashed = (RESULTS / "during" / "order.txt").read_text(encoding="utf-8").splitlines()
    assert answer.endswith("has 3 processors and 640 MiB of memory.")
    assert 0.1 <= float(crashed) - float(began) < 0.15
