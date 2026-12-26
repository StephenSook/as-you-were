"""The round `next.sh left`: what is written down of a connection whose machine is gone, and how that is judged."""
import json
from pathlib import Path
import signal
import socket
import struct
import subprocess
import sys
import time

import pytest

NEXT = Path(__file__).with_name("next")
IDS = {"stays": "mch_1", "wide": "mch_2", "broken": "mch_3"}
# One connection for each card: a machine's first has its name, and the others a number too.
OF = {"stays": "stays", "wide": "wide", **{f"wide-{card}": "wide" for card in range(2, 10)}, "broken": "broken"}


def round_of(folder, steps=None, changed=()):
    """A round in which each one is as it should be, but for what is changed. None: nothing is known of that one."""
    went = {"stays": "goes on", "wide": "goes on", "broken": "does NOT go on", **(steps or {})}
    said, changed = [], dict(changed)
    for name in OF:
        end = {"machine": name, "last": 101.5, "count": 900, "out_of_order": 0, "boots": ["a"], "ended": None}
        if name == "broken":
            end |= {"last": 100.0, "ended": "ConnectionResetError", "at": 101.6}
        said.append({"machine": name, "began": 50.0})
        if name != "broken":
            said.append({"machine": name, "silent_from": 100.0, "seconds": 1.4})
        if changed.get(name, {}) is not None:
            said.append(end | changed.get(name, {}))
    (folder / "far.jsonl").write_text("".join(json.dumps(line) + "\n" for line in said))
    (folder / "machines.txt").write_text("".join(f"{name} {IDS[name]}\n" for name in IDS))
    (folder / "steps.txt").write_text("".join(f"900 ms machine {IDS[name]} {word}\n" for name, word in went.items() if word))


def judged(folder):
    done = subprocess.run([sys.executable, "-I", NEXT / "left.py", folder], capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr


def test_a_round_in_which_each_one_is_as_it_should_be(tmp_path):
    round_of(tmp_path)
    code, said = judged(tmp_path)
    assert code == 0 and "each one is as it should be" in said, said


def test_a_machine_with_a_slow_disk_goes_on_too(tmp_path):
    round_of(tmp_path, {"stays": "still waits for its disks after 1000 ms, and nothing here waits with it: data"})
    code, said = judged(tmp_path)
    assert code == 0 and "stays: the machine goes on" in said, said


@pytest.mark.parametrize("who, change", [
    ("broken", {"ended": None}),                      # whoever has the connection waits for ever
    ("wide", {"ended": "ConnectionResetError", "at": 101.6}),
    ("wide", {"boots": ["a", "b"]}),
    ("wide-9", {"ended": "ConnectionResetError", "at": 101.6}),
    ("wide-9", None),
    ("wide-5", {"last": 100.0}),                      # its card has been silent since the crash
    ("broken", {"ended": "closed"}),                  # a machine that ended in order was not the crash's
    ("broken", {"at": 100.1}),                        # it ended before the crash
    ("broken", None),
    ("stays", {"ended": "ConnectionResetError", "at": 102.0}),
    ("stays", {"boots": ["a", "b"]}),                 # it was started anew
    ("stays", {"out_of_order": 1}),
    ("stays", None),
])
def test_one_that_is_not_as_it_should_be_is_named(tmp_path, who, change):
    round_of(tmp_path, changed={who: change})
    code, said = judged(tmp_path)
    assert code == 1 and f"\n{who}: " in "\n" + said.split("silent for")[-1], said


@pytest.mark.parametrize("who, word", [("wide", "does NOT go on"), ("broken", "goes on"), ("broken", None), ("stays", None), ("stays", "does NOT go on")])
def test_what_the_second_linux_did_counts_too(tmp_path, who, word):
    round_of(tmp_path, steps={who: word})
    code, said = judged(tmp_path)
    assert code == 1 and f"{who}: that is not as it should be" in said, said


def test_the_round_that_is_kept_is_as_it_should_be():
    code, said = judged(NEXT.parents[2] / "results/left/named-left-2/left")
    assert code == 0 and said.count("it is still open, with 1 Linux at its other end") == 10, said


def test_a_damaged_machine_that_goes_on_is_named(tmp_path):
    round_of(tmp_path, steps={"broken": "goes on"}, changed={"broken": {"ended": None, "last": 101.5}})
    code, said = judged(tmp_path)
    assert code == 1 and "broken: that is not as it should be" in said, said


def test_a_round_without_a_pause_had_no_crash(tmp_path):
    round_of(tmp_path)
    far = tmp_path / "far.jsonl"
    far.write_text("".join(line for line in far.read_text().splitlines(True) if "silent_from" not in line))
    code, said = judged(tmp_path)
    assert code == 1 and "stays: that is not as it should be" in said, said


def test_the_far_end_writes_down_how_a_connection_ended(tmp_path):
    """One is ended by a reset, one in order, one had a pause and is still open."""
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    file = tmp_path / "far.jsonl"
    far = subprocess.Popen([sys.executable, "-I", NEXT / "far.py", "127.0.0.1", str(port), file])
    try:
        peers = {}
        for name in ("reset", "ends", "stays"):
            for _ in range(100):
                try:
                    peers[name] = socket.create_connection(("127.0.0.1", port))
                    break
                except ConnectionRefusedError:
                    time.sleep(.05)
            peers[name].sendall(f"{name} boot-1 0\n".encode())
        time.sleep(.5)
        peers["stays"].sendall(b"stays boot-1 1\nstays boot-2 7\n")
        peers["reset"].setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        peers["reset"].close()
        # To close it with words that it has not read would be a reset too.
        peers["ends"].shutdown(socket.SHUT_WR)
        time.sleep(.5)
    finally:
        far.send_signal(signal.SIGTERM)
        assert far.wait(10) == 0
    said = [json.loads(line) for line in file.read_text().splitlines()]
    ends = {line["machine"]: line for line in said if "ended" in line}
    assert {name: line["ended"] for name, line in ends.items()} == {
        "reset": "ConnectionResetError", "ends": "closed", "stays": None}
    assert ends["stays"]["boots"] == ["boot-1", "boot-2"] and ends["stays"]["out_of_order"] == 1
    pauses = [line for line in said if "seconds" in line]
    assert [line["machine"] for line in pauses] == ["stays"] and .4 < pauses[0]["seconds"] < 2
