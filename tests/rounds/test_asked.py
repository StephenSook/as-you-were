"""What asked.sh calls a pass: the way stays open while neither side says anything, and udev has looked at the device."""

import pathlib
import sys
import threading

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import asked

STEPS = "  1934 ms the network is there\n  1950 ms machine mch_a goes on\n  1960 ms machine mch_b goes on\n"
DEVICES = (
    "lo addr_assign_type=0 \nvx-ing addr_assign_type=3 USEC_INITIALIZED=2500000 ID_NET_LINK_FILE=/x/99-default.link\n"
)
TOLD = {"silence_s": 2.0, "after_quiet_s": 0.003, "again_s": 0.002}


@pytest.mark.parametrize(
    ("told", "steps", "devices", "wrong", "lacks"),
    [
        ({}, STEPS, DEVICES, 0, 0),
        ({"after_quiet_s": 5.2}, STEPS, DEVICES, 1, 0),
        ({"again_s": 0.6}, STEPS, DEVICES, 1, 0),
        ({}, STEPS, DEVICES.replace("2500000", "7500000"), 0, 1),
        ({}, STEPS, "vx-ing addr_assign_type=3 \n", 0, 1),
        ({}, STEPS, DEVICES.replace("99-default", "10-other"), 0, 1),
        ({}, "1934 ms the network is there\n", DEVICES, 0, 1),
    ],
)
def test_what_is_a_pass(told, steps, devices, wrong, lacks):
    found = asked.judge({**TOLD, **told}, steps, devices)
    assert (len(found[1]), len(found[2])) == (wrong, lacks), found


def test_the_machine_says_only_what_it_was_asked_for():
    threading.Thread(target=asked.machine, daemon=True).start()
    side = asked.Caller("127.0.0.1", asked.PORT)
    assert side.ask() < asked.PROMPT and side.asked == 2
    side.way.settimeout(0.2)
    with pytest.raises(TimeoutError):
        side.way.recv(1)
