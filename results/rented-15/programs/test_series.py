#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""series.py with its five rounds, by itself and as pair.sh of results/rented-13 asks it, with all the programs around that one played. It needs Bash and
ssh-keygen, and no server."""
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
import series  # noqa: E402

LAST, DAY = 1798750800, "2026-12-30T05:00:00Z"
cases, red = 0, 0


def case(name, result, right):
    global cases, red
    fine = bool(right(result) if callable(right) else result == right)
    cases, red = cases + 1, red + (not fine)
    print("ok " if fine else "RED", name, "" if fine else repr(result)[:600], flush=True)


ROOM = Path(tempfile.mkdtemp())
for key in ("own", "other"):
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", ROOM / key], check=True)
PRINT = {key: subprocess.run(["ssh-keygen", "-lf", ROOM / f"{key}.pub"], capture_output=True, text=True).stdout.split()[1] for key in ("own", "other")}
# The journal is asked for all logins since a moment. While no round is there yet, it has only those of before.txt.
SERVER = f"""case "$1 $3" in
  show*) echo "listener_address=192.0.2.1"; echo "login_file={ROOM}/own" ;;
  "ssh journalctl -q"*) since=${{3#*--since=@}} its=before.txt; ls now.played > /dev/null 2>&1 && its=after.txt; echo "$its" >> asked.txt
    [ "$its" != after.txt ] || [ ! -e slow ] || sleep 60; [ "$its" != after.txt ] || [ ! -e later.txt ] || [ "$(grep -c after.txt asked.txt)" = 1 ] || its=later.txt
    awk -v since="${{since%% *}}" '$1 >= since' "$its"; [ ! -s after.txt.code ] || [ "$its" != after.txt ] || exit 1 ;;
  *) exit 9 ;;
esac
"""
PLAYED = """import json, os, sys, time
from pathlib import Path
if sys.argv[1:] == ["may-begin"]:
    Path("now.played").unlink(missing_ok=True)
    sys.exit(0)
out, its = Path(sys.argv[2]), json.loads(Path("play.json").read_text())
Path("now.played").touch()
(out / "load").mkdir(parents=True)
(out / "looks").mkdir()
(out / "load/word.txt").write_text(its["load"] + " and more\\n")
if its["rows"] is not None:
    (out / "rounds.jsonl").write_text("".join(json.dumps(dict(crash=n + 1)) + "\\n" for n in range(its["rows"])))
if its["stopped"]:
    (out / "stopped.txt").write_text(its["stopped"] + "\\n")
raw = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
Path(f"{out}.panics").write_text("".join(f"{raw - s * 10**9} {raw - s * 10**9} A\\n" for s in (100, 50)[:its["panics"]]))
sys.exit(its["loop"])
"""
PANICS = "import sys, time\nopen(sys.argv[1], 'w').close()\ntime.sleep(60)\n"
COUNT = "import json, sys\nits = json.load(open('play.json'))\nprint(its['{0}'][1])\nsys.exit(its['{0}'][0])\n"
PROGRAMS = [name for name in ("pair.sh", "word.sh", "series.py", "beside.py", "logins.py") if (HERE / name).exists()]


def ledger(*starts, day=DAY):
    """The lines of the ledger for these starts: ("round-1", "HELD"). A start without a word has only its begin."""
    return "".join(f"{day} {name} begins\n" + (f"{day} {name} ended: {word}\n" if word else "") for name, word in starts)


def place(folders=(), lines=None, first=2**40):
    """A new place with the programs, these folders of rounds and this ledger."""
    folder = Path(tempfile.mkdtemp()) / "programs"
    for part in ("tests/metal", "tests/hundred", "tests/rounds/next", "state/metal-2"):
        (folder / part).mkdir(parents=True)
    for program in PROGRAMS:
        shutil.copy(HERE / program, folder)
    text = (folder / "series.py").read_text()
    assert text.count(f"FIRST = {series.FIRST}") == 1
    (folder / "series.py").write_text(text.replace(f"FIRST = {series.FIRST}", f"FIRST = {first}"))
    (folder / "server.json").write_text(json.dumps(dict(last_begin=2**40, last_order=2**40)))
    for name, word in folders:
        (folder / name).mkdir()
        if word:
            (folder / name / "word.txt").write_text(word + "\n")
    if lines is not None:
        (folder.parent / "rented-15-series.txt").write_text(lines)
    return folder


def line(key, seconds=0):
    return f"{time.time() + seconds:.6f} a sshd[1]: Accepted publickey for root from 192.0.2.9 port {len(key) * 1000 + int(seconds)} ssh2: ED25519 {PRINT[key]}\n"


OWN = [("own", -140), ("own", -80), ("own", -20)]  # Before the first crash, between the two, and after the second one


def pair(name="round-1", folder=None, before=None, after=OWN, later=None, code="", kill=False, lost=False, **more):
    """What pair.sh ends with, its word, and the place."""
    folder = folder or place(lines="")
    old = [line("own", -200)] if before is None else before
    made = lambda ones: "".join(one if " " in one else line(*((one, -10) if isinstance(one, str) else one)) for one in ones)
    its = dict(loop=0, rows=2, panics=2, load="HELD", stopped="", second=(0, "HELD"), whole=(0, "whole"), third=(0, "HELD through 2"), repaired=(0, "HELD through 2")) | more
    for path, text in {"tests/metal/server.sh": SERVER, "round.py": PLAYED, "tests/hundred/panics.py": PANICS, "tests/hundred/count.py": COUNT.format("second"), "tests/rounds/next/whole.py": COUNT.format("whole"),
                       "third.py": COUNT.format("third"), "third-repaired.py": COUNT.format("repaired"), "play.json": json.dumps(its), "state/metal-2/console.txt": "", "before.txt": "".join(old),
                       "after.txt": "".join(old[lost:]) + made(after), "after.txt.code": code, **({"slow": ""} if kill else {}), **({"later.txt": "".join(old) + made(later)} if later is not None else {})}.items():
        (folder / path).write_text(text)
    it = subprocess.Popen(["bash", folder / "pair.sh", name], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, start_new_session=True, env=os.environ | dict(AYW_STATE=str(folder / "state"), LAST="1", ORDER="1,0"))
    if kill:
        until = time.monotonic() + 30
        while not (folder / "asked.txt").exists() or "after.txt" not in (folder / "asked.txt").read_text():
            if it.poll() is not None or time.monotonic() > until:
                it.kill()
                return it.wait(), f"pair.sh did not come to the logins: {it.communicate()[0][-300:]}", folder
            time.sleep(0.1)
        time.sleep(0.5)
        os.killpg(it.pid, signal.SIGKILL)
        (folder / "slow").unlink()
    said = it.communicate(timeout=90)[0]
    word = (folder / name / "word.txt").read_text().strip() if (folder / name / "word.txt").exists() else said.strip().splitlines()[-1] if said.strip() else ""
    return it.returncode, word, folder


only = lambda back: back[:2]
HELD = [(f"round-{n}", "HELD") for n in range(1, 6)]

# As pair.sh asks it
back = pair()
case("a round that is held", only(back), (0, "HELD"))
case("the ledger has its begin and its word", [l.split(" ", 1)[1] for l in (back[2].parent / "rented-15-series.txt").read_text().splitlines()], ["round-1 begins", "round-1 ended: HELD"])
case("the fifth one is the last", only(pair("round-5", folder=place(HELD[:4], ledger(*HELD[:4])))), (0, "HELD"))
case("a sixth one is not begun", only(pair("round-6", folder=place(HELD, ledger(*HELD)))), (4, "the series is over: 5 rounds are held"))
case("nor one after a lost one", only(pair("round-2", folder=place([("round-1", "LOST")], ledger(("round-1", "LOST"))))), (4, "the series is over: round-1 is LOST"))


def rounds(starts=(), now=1798700000, day=DAY):
    """What series.py says after these starts, with folders and a ledger that say the same."""
    folders, count = [], {}
    for name, word in starts:
        if word == "NOT BEGUN":
            count[name] = count.get(name, 0) + 1
            name = f"{name}-not-begun-{count[name]}"
        folders.append((name, word))
    folder = place(folders, ledger(*starts, day=day))
    name, why = series.may(folder, folder.parent / "rented-15-series.txt", now, LAST)
    return name or why


FIRST, NOT = series.FIRST, ("round-3", "NOT BEGUN")
case("the first round", rounds(), "round-1")
case("at 20:00 UTC of the last day it may still begin", rounds(now=FIRST), "round-1")
case("a second later the series does not begin at all", rounds(now=FIRST + 1), lambda s: "does not begin any more" in s)
case("a series that has begun goes on then", rounds(HELD[:3], now=FIRST + 1), "round-4")
case("also one whose first round did not begin", rounds([("round-1", "NOT BEGUN")], now=FIRST + 1), "round-1")
case("no round begins after 21:00 UTC", rounds(HELD[:3], now=LAST + 1), lambda s: "too late" in s)
case("the fifth", rounds(HELD[:4]), "round-5")
case("there is no sixth", rounds(HELD), "the series is over: 5 rounds are held")
for word in ("NOT HELD", "LOST"):
    case(f"after {word} nothing begins", rounds(HELD[:2] + [("round-3", word)]), f"the series is over: round-3 is {word}")
case("after a round without a word nothing begins", rounds(HELD[:2] + [("round-3", "")]), lambda s: "round-3 has begun, and its word is missing" in s)
case("a second start of a round that did not begin", rounds(HELD[:2] + [NOT]), "round-3")
case("a third one", rounds(HELD[:2] + [NOT] * 2), "round-3")
case("no fourth one", rounds(HELD[:2] + [NOT] * 3), "the series is over: round-3 did not begin 3 times")
case("a round that was left out", rounds(HELD[:2] + [("round-4", "HELD")]), lambda s: "round-4 stands in the ledger in the place of round-3" in s)
case("a round after the lost one", rounds(HELD[:2] + [("round-3", "LOST"), ("round-4", "HELD")]), "the series is over: round-3 is LOST")
folder = place(HELD[:1], ledger(*HELD[:1]) + "something else\n")
case("another line in the ledger", series.may(folder, folder.parent / "rented-15-series.txt", 1798700000, LAST)[1], lambda s: "no line of this ledger" in s)
print(f"{cases} cases, {red} RED")
sys.exit(bool(red))
