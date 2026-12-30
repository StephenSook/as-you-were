#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""round.py, word.sh and order.py without a server. In the folder where round.py plays, with trial.py, real.py and tests/ beside it"""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import types

HERE = Path(__file__).resolve().parent
room = Path(tempfile.mkdtemp())
FULL = dict(processors=16, first_threads=8, card_driver="ice", card_ports=["0000:01:00.0", "0000:01:00.1"], card_names=["enp1s0f0np0", "enp1s0f1np1"], graphics="0000:07:00.0",
            usb="0000:07:00.4", last_begin=1798739100, last_order=1798740000, most_crashes=100, filled_in="a day")
(room / "full.json").write_text(json.dumps(FULL))
os.environ.update(SERVER_JSON=str(room / "full.json"), ORDER="5,0")
import importlib.util  # noqa: E402
spec = importlib.util.spec_from_file_location("round_", HERE / "round.py")  # `round` is a word of Python itself
mine = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mine)
cases, red = [], 0


def case(name, result, right):
    global red
    fine = bool(right(result) if callable(right) else result == right)
    red += not fine
    cases.append(name)
    print("ok " if fine else "RED", name, "" if fine else repr(result))


def refuses(its):
    path = room / "one.json"
    path.write_text(json.dumps(its))
    try:
        mine.settings(path)
    except SystemExit as error:
        return str(error)
    return "taken"


case("a full server.json is taken", refuses(FULL), "taken")
for name in mine.NEEDED:
    case(f"without {name} nothing is played", refuses(FULL | {name: None}), lambda said, name=name: name in said)
case("the file as it is published is not filled in", refuses(json.loads((HERE / "server.json").read_text())) if json.loads((HERE / "server.json").read_text())["filled_in"] is None else "not filled in", lambda said: "not filled in" in said)
case("no graphics unit at all is fine", refuses(FULL | dict(graphics=None, usb=None)), "taken")
case("only one of the graphics unit and its controller is not", refuses(FULL | dict(usb=None)), lambda said: "only one" in said)


def ordered(at, last, crashed=False):
    """What becomes of an order at this moment"""
    given, keep = [], (mine.time.time, mine.trial_crash)
    mine.time.time, mine.trial_crash = (lambda: at), (lambda *words: given.append(words) or (1, 2))
    try:
        mine.crash(types.SimpleNamespace(args=types.SimpleNamespace(last=last), crashed=crashed), "2", 5)
    except Exception as error:
        return type(error).__name__ + (" and it was ordered" if given else "")
    finally:
        mine.time.time, mine.trial_crash = keep
    return "ordered" if given else "nothing"


case("an order in time is given", ordered(1798739999, 1798740000), "ordered")
case("one after the last moment is not", ordered(1798740001, 1798740000), "Incomplete")
case("nor after an earlier moment that was handed in", ordered(1798739000, 1798738000), "Incomplete")
case("nor when a later one was handed in", ordered(1798740001, 1798790000), "Incomplete")
case("after the first crash that ends the round as a loss", ordered(1798740001, 1798740000, crashed=True), "Loss")
row = lambda n, ms: dict(crash=n, after_panic_ms=dict(protected=ms))
case("a yes after 240 s is in time", mine.late([row(1, 9000), row(2, 240000)]), [])
case("a later one is not", mine.late([row(1, 9000), row(2, 240001)]), [2])
TURN = "".join(f"[    {at}] ice 0000:01:00.{port}: {what}\n" for at, port, what in ((0.9, 0, "The DDP package was successfully loaded"), (1.0, 0, "DCB is enabled in the hardware"), (1.1, 1, "DDP package already present on device"), (1.2, 1, "DCB is enabled in the hardware")))
case("ports in turn are right", mine.ports(TURN), [])
case("both at once are told", mine.ports(TURN.replace("1.0]", "1.15]")), lambda back: len(back) == 1)
mine.IS["card_driver"] = "mlx5_core"
case("with another driver the look is left out", mine.ports("nothing"), [])
mine.IS["card_driver"] = "ice"
case("the card's lines are kept", [bool(mine.real.CARD.search(line)) for line in ("[ 1.0] ice 0000:01:00.0: x", "[ 1.0] enp1s0f1np1: link", "[ 1.0] nvme nvme0: x", "[ 1.0] service: x")], [True, True, False, False])
case("the last moment, the most crashes and the places are the server's", (mine.real.LAST, mine.real.MOST["row"], mine.real.GRAPHICS, mine.real.USB), (1798740000, 100, "0000:07:00.0", "0000:07:00.4"))


def begins(at):
    """What pair.sh is told before a round."""
    keep, words, mine.time.time, sys.argv = mine.time.time, sys.argv, lambda: at, ["round.py", "may-begin"]
    try:
        return mine.main()
    finally:
        mine.time.time, sys.argv = keep, words


case("a round may begin at 17:45", begins(1798739100), 0)
case("and none a second later", begins(1798739101), 4)
sys.path.insert(0, str(HERE))
import look  # noqa: E402
LINE = ("BOOT_IMAGE=/vmlinuz-7.0.0-56-generic root=UUID=0f0e0d0c-1111-2222-3333-444455556666 ro rd.md.uuid=01234567:89abcdef:01234567:89abcdef md=d0:aa:bb "
        "ip=192.0.2.7::192.0.2.1:255.255.255.0:its-name:eno1:off ip=[2001:db8::7]::[2001:db8::1]:64:its-name:eno1:off ds=provider provider hostname=its-name "
        "crashkernel=2880M memmap=8192M$0x100000000 console=ttyS1,115200n8 raise.boot=0f0e0d0c-1111-2222-3333-444455556666")
shown = look.clean(LINE)
case("the boot line has no id, address or name left", [w for w in ("0f0e", "89abcdef", "192.0.2", "2001:db8", "its-name", "provider", "aa:bb") if w in shown], [])
case("and still says what the kernel was told", all(w in shown for w in ("crashkernel=2880M", "memmap=8192M$0x100000000", "console=ttyS1,115200n8", "ip=(left out)", "/vmlinuz-7.0.0-56-generic")), True)


def word(panics="1 A\n2 A\n", stopped=None, second="HELD\n", rc="0", count="0", its="0", load="HELD", third="HELD through 2"):
    out = Path(tempfile.mkdtemp())
    (out / "panics.txt").write_text(panics)
    (out / "second-count.txt").write_text(second)
    if stopped:
        (out / "stopped.txt").write_text(stopped)
    return subprocess.run(["bash", HERE / "word.sh", out, rc, count, its, load, third], capture_output=True, text=True).stdout.split(":")[0].strip()


case("all say so: HELD", word(), "HELD")
case("the third counter does not know: NOT HELD", word(third="NOT KNOWN listens machine's clock ahead"), "NOT HELD")
case("it counts one crash only: NOT HELD", word(third="HELD through 1"), "NOT HELD")
case("it says lost: LOST", word(third="LOST panic 2, listens TCP reset"), "LOST")
case("the second counter says lost: LOST", word(second="LOST: the machine\nLOST\n", count="1"), "LOST")
case("the load lost a number: LOST", word(load="LOST"), "LOST")
case("the server is not whole: NOT HELD", word(its="1"), "NOT HELD")
case("the loop ended with a fault of its own: NOT HELD", word(rc="1"), "NOT HELD")
case("before any crash: NOT BEGUN", word(panics="", stopped="NOT BEGUN 12:00:00 UTC: no login\n", rc="2", count="2", its="1", load="without a word", third="no word"), "NOT BEGUN")
case("a panic was heard, so it did begin", word(panics="1 A\n", stopped="NOT BEGUN 12:00:00 UTC: x\n", rc="2", count="1", its="1", load="without a word", third="NOT KNOWN"), "NOT HELD")
case("an order without a panic is not called not begun", word(panics="", stopped="LOST 12:00:00 UTC: the console is silent\n", rc="1", count="2", its="1", load="without a word", third="NOT KNOWN"), "NOT HELD")

KNOWN = "a8dce5df57ae2a7be783fd01dbd53a14c118a8a5c93ab1cb402bd338662a411ef69593f464b2062aaeaf2bf557455c29"  # The beacon's round 35240732, from results/rented-12
sys.path.insert(0, str(HERE))
import order  # noqa: E402
seed, drawn = order.order(KNOWN, 16)
case("the seed is the one of results/rented-12 for this signature", seed, 420307619)
case("50 processors, none of them 0 and none that is not there", (len(drawn), min(drawn) >= 1, max(drawn) <= 15), (50, True, True))
case("the same signature gives the same", order.order(KNOWN, 16)[1] == drawn, True)
case("all 15 come in many draws", len({p for k in range(40) for p in order.order(f"{k:096x}", 16)[1]}), 15)
case("without the number of processors nothing is drawn", subprocess.run([sys.executable, HERE / "order.py", "1", KNOWN], capture_output=True, text=True).returncode if json.loads((HERE / "server.json").read_text())["processors"] is None else 1, 1)
print(f"{len(cases)} cases, {red} RED")
sys.exit(bool(red))
