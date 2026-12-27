"""A round of switch.sh passes only if a question was lost and the first packet came soon after the switch opened."""

import pathlib
import struct
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import switch


def told(**changed):
    return {"passes_nothing_ms": 300, "asked": [40.0, 90.0, 340.0], "opened": 301.5, "first": 340.8} | changed


def test_soon_after_the_switch_opened():
    line, wrong, lacks = switch.judge(told())
    assert (wrong, lacks) == ([], [])
    assert line.startswith("2 questions were lost in the first 302 ms") and line.endswith("39 ms after that")


def test_what_is_no_pass():
    assert switch.judge(told(asked=[40.0, 1040.0], first=1041.0))[1], "it asked again after a second"
    assert switch.judge(told(first=None))[1], "nothing came at all"
    assert switch.judge(told(asked=[340.0]))[2], "the switch was open before anybody asked"


def test_what_a_frame_is():
    to, other = b"\xff" * 6, b"\x02" * 6
    question = to + other + struct.pack("!HHHBBH", 0x0806, 1, 0x0800, 6, 4, 1)
    answer = other + other + struct.pack("!HHHBBH", 0x0806, 1, 0x0800, 6, 4, 2)
    packet = other + other + b"\x08\x00" + b"\x45" * 20
    to_all = to + other + b"\x08\x00" + b"\x45" * 20
    assert [switch.kind(frame) for frame in (question, answer, packet, to_all)] == ["asks", None, "packet", None]
