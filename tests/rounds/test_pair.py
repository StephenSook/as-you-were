# SPDX-License-Identifier: Apache-2.0
"""What pair.py makes of the answers of two servers. "ssh" is a program of this test: the real thing needs two servers, and was
tried on virtual ones."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

PAIR = Path(__file__).parents[1] / "metal/pair.py"
spec = importlib.util.spec_from_file_location("pair", PAIR)
pair = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pair)
WORDS = ["one", "192.0.2.1", "192.0.2.11", "two", "192.0.2.2", "192.0.2.12"]
# "wrong" holds the beginning of one order that goes wrong: "<login> <order> <its words>".
SSH = f"""#!{sys.executable}
import json, os, shlex, sys
login, command = sys.argv[-2:]
sys.stdin.read()
words = shlex.split(command)[3:]
line = " ".join([login, *words])
print(line, file=open(os.environ["FAKE"] + "/asked", "a"))
wrong = open(os.environ["FAKE"] + "/wrong").read()
bad = bool(wrong) and line.startswith(wrong)
before = dict(card="private0", width=int(os.environ["WIDTH"]), up=True, all=[["192.0.2.0", 24]])
if words[0] == "take":
    if bad:
        sys.exit("somebody has taken this server: a round")
    print(json.dumps(dict(before=before, back="back " + login, own=words[1])))
elif words[0] == "look":
    print(json.dumps(dict(before, width=9) if bad else before))
elif words[0] == "hear":
    print("hears", flush=True)
    if not bad:
        print(1 if before["width"] >= 1500 else 2)
sys.exit(bad)
"""


def asked(at, wrong="", words=WORDS, width=1500):
    (at / "ssh").write_text(SSH)
    (at / "ssh").chmod(0o755)
    (at / "wrong").write_text(wrong)
    (at / "asked").write_text("")
    env = dict(os.environ, PATH=f"{at}:{os.environ['PATH']}", FAKE=str(at), WIDTH=str(width))
    run = subprocess.run([sys.executable, "-I", PAIR, *words], env=env, capture_output=True, text=True, timeout=60)
    return run.returncode, run.stdout, (at / "asked").read_text().splitlines()


@pytest.mark.parametrize("width, way", [(1500, "do"), (1450, "dont")])
def test_all_pairs_in_both_directions(tmp_path, width, way):
    code, said, done = asked(tmp_path, width=width)
    assert code == 0 and "this network carries it all" in said, said
    pings = [line.split()[2:] for line in done if " ping " in line]
    ways = {(a, b) for one, two in ((WORDS[1:3], WORDS[4:6]), (WORDS[4:6], WORDS[1:3])) for a in one for b in two}
    assert len(pings) == 16 and {(a, b) for a, b, size, _ in pings if size == "1500"} == ways == \
        {tuple(line.split()[2:4]) for line in done if " say " in line}
    assert {how for *_, size, how in pings if size == "1500"} == {way}


@pytest.mark.parametrize("wrong", ["one ping 192.0.2.11 192.0.2.2 84", "two ping 192.0.2.12 192.0.2.11 1500", "two hear private0 192.0.2.11"])
def test_one_that_does_not_arrive_is_named(tmp_path, wrong):
    code, said, done = asked(tmp_path, wrong)
    assert code == 1 and "DOES NOT CARRY ALL OF IT" in said and "NO" in said, said
    assert "one give back one" in done and "two give back two" in done


def test_nothing_is_tried_when_the_other_server_refuses(tmp_path):
    code, said, done = asked(tmp_path, "two take")
    assert code == 2 and "NOTHING WAS TRIED: two: somebody has taken this server: a round" in said, said
    assert [line.split()[:2] for line in done] == [["one", "take"], ["two", "take"], ["one", "give"], ["one", "look"]]


def test_a_card_that_is_another_one_afterwards_is_not_well(tmp_path):
    code, said, _ = asked(tmp_path, "two look")
    assert code == 1 and "two: NOT AS IT WAS BEFORE" in said and "one: as it was before" in said, said


def test_it_wants_two_servers(tmp_path):
    assert asked(tmp_path, words=WORDS[:5])[0] == 2 and asked(tmp_path, words=[])[0] == 2


def test_the_way_back_of_a_card_that_was_off(tmp_path):
    before = dict(card="private0", width=1500, up=False, all=[])
    assert pair.undo(before, ["192.0.2.1/24", "192.0.2.11/24"]) == (
        "ip address delete 192.0.2.1/24 dev private0; ip address delete 192.0.2.11/24 dev private0; "
        "ip link set private0 mtu 1500; ip link set private0 down; rmdir " + str(pair.LOCK))
    assert "down" not in pair.undo(dict(before, up=True), ["192.0.2.11/24"])


# A server for take: "ip" changes one card in a file, "systemd-run" keeps the words of the timer. FAKE/die has the change at
# which the login ends with a kill, as when the way there breaks off in the middle.
IP = f"""#!{sys.executable}
import json, os, signal, sys
at, words = os.environ["FAKE"], [word for word in sys.argv[1:] if word not in ("-j", "-4")]
card = json.load(open(at + "/card"))
if words[1] == "show":
    here = [dict(ifname="private0", mtu=card["mtu"], flags=["UP"] * card["up"],
                 addr_info=[dict(local=one.split("/")[0], prefixlen=int(one.split("/")[1])) for one in card["all"]])]
    print(json.dumps(dict(address=here, route=[dict(dev="public0")], neighbour=[])[words[0]]))
    sys.exit()
if " ".join(words).startswith(open(at + "/die").read() or "-"):
    os.kill(os.getppid(), signal.SIGKILL)
    sys.exit()
if not os.path.exists(at + "/timer"):
    print("a change before the timer runs", file=open(at + "/early", "a"))
if words[:2] == ["address", "add"]:
    card["all"].append(words[2])
elif words[:2] == ["address", "delete"]:
    card["all"].remove(words[2])
elif "mtu" in words:
    card["mtu"] = int(words[-1])
else:
    card["up"] = words[-1] == "up"
json.dump(card, open(at + "/card", "w"))
"""
TIMER = f"""#!{sys.executable}
import os, sys
print(sys.argv[-1], file=open(os.environ["FAKE"] + "/timer", "w"))
"""
TAKE = """
import importlib.util, os, pathlib, sys
spec = importlib.util.spec_from_file_location("pair", sys.argv[1])
pair = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pair)
os.geteuid, pair.busy, pair.LOCK = lambda: 0, lambda: None, pathlib.Path(sys.argv[2])
pair.take(*sys.argv[3:])
"""


@pytest.mark.parametrize("die", ["link set private0 up", "address add 192.0.2.1/24", "address add 192.0.2.11/24", ""])
def test_a_server_takes_it_back_by_itself_when_the_program_is_cut_off(tmp_path, die):
    before = dict(mtu=1500, up=False, all=[])
    for name, text in ("ip", IP), ("systemd-run", TIMER), ("ping", "#!/bin/sh\nexit 1\n"):
        (tmp_path / name).write_text(text)
        (tmp_path / name).chmod(0o755)
    (tmp_path / "card").write_text(json.dumps(before))
    (tmp_path / "die").write_text(die)
    env = dict(os.environ, PATH=f"{tmp_path}:{os.environ['PATH']}", FAKE=str(tmp_path))
    taken = subprocess.run([sys.executable, "-c", TAKE, PAIR, tmp_path / "lock", "192.0.2.1/24@private0", "192.0.2.11"],
                           env=env, capture_output=True, text=True, timeout=30)
    assert taken.returncode == (-9 if die else 0), taken.stderr
    assert (tmp_path / "lock").is_dir() and not (tmp_path / "early").exists()
    if not die:
        assert json.loads((tmp_path / "card").read_text()) == dict(mtu=1500, up=True, all=["192.0.2.1/24", "192.0.2.11/24"])
    # Ten minutes later.
    (tmp_path / "die").write_text("")
    subprocess.run(["/bin/sh", "-c", (tmp_path / "timer").read_text()], env=env, capture_output=True, timeout=30)
    assert json.loads((tmp_path / "card").read_text()) == before and not (tmp_path / "lock").exists()


def test_the_port_is_the_one_of_virtax():
    source = PAIR.parents[2] / "virtax/worker/network/maps/src/lib.rs"
    assert f"pub const GENEVE_PORT: u16 = {pair.PORT};" in source.read_text(encoding="utf-8")
