"""cpu/looked.py: does it see a register that was changed without a crash, and does it say so when it cannot know?"""
import runpy
from pathlib import Path

import pytest

look = runpy.run_path(str(Path(__file__).with_name("cpu") / "looked.py"))["look"]
START = "odd: BEGIN seed=1 calls=0\nodd: holds rax\nodd: turn=1 right=1 wrong=0\n"
WRONG = "odd: WRONG turn={0} PL0_SSP was=ffffda6a6d4d4ce8 is=0\nodd: WRONG turn={0} ISST was=2d4cee2b739d is=0\nodd: turn={0} right=9 wrong=2\n"


def folder(at, *after):
    """What the machine said grows with each order."""
    said = START
    (at / "before.txt").write_text(said)
    for name, more in after:
        said += more
        (at / name).write_text(said)
    return at


def turn(number):
    return f"odd: turn={number} right={number} wrong=0\n"


def test_a_machine_that_keeps_its_registers(tmp_path):
    lines, code = look(folder(tmp_path, ("registers-1.txt", turn(64)), ("registers-2.txt", ""), ("interrupt-1.txt", turn(128))))
    assert code == 0 and lines == ["2 orders to say the registers: no register changed", "1 interrupts from outside: no register changed"]


def test_a_register_that_was_changed_is_named_with_the_order(tmp_path):
    lines, code = look(folder(tmp_path, ("registers-1.txt", turn(64)), ("interrupt-1.txt", WRONG.format(70)), ("interrupt-2.txt", turn(128)),
                              ("interrupt-10.txt", WRONG.format(130))))
    assert code == 1 and lines[0].endswith("no register changed")
    assert lines[1] == "3 interrupts from outside: PL0_SSP changed after 2, ISST changed after 2"


@pytest.mark.parametrize("after,why", [
    ([], "there were no orders to say the registers"),
    ([("registers-1.txt", turn(64))], "there were no interrupts from outside"),
    ([("registers-1.txt", turn(64)), ("interrupt-1.txt", "")], "did not go on after the interrupts"),
    ([("registers-1.txt", ""), ("interrupt-1.txt", turn(64))], "did not go on after the orders"),
])
def test_what_cannot_be_known_is_said(tmp_path, after, why):
    lines, code = look(folder(tmp_path, *after))
    assert code == 2 and why in lines[0]


@pytest.mark.parametrize("before,why", [("", "did not hold"), (START + WRONG.format(2), "had changed registers")])
def test_what_was_wrong_before_is_no_answer(tmp_path, before, why):
    at = folder(tmp_path, ("registers-1.txt", turn(64)), ("interrupt-1.txt", turn(128)))
    (at / "before.txt").write_text(before)
    lines, code = look(at)
    assert code == 2 and why in lines[0]


def test_another_start_of_the_machine_is_no_answer(tmp_path):
    at = folder(tmp_path, ("registers-1.txt", turn(64)), ("interrupt-1.txt", turn(128)))
    (at / "interrupt-1.txt").write_text("odd: BEGIN seed=2 calls=0\n" + turn(256))
    assert look(at)[1] == 2
