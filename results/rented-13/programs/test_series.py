#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""series.py, and pair.sh with all the programs around it played. It needs Bash and ssh-keygen, and no server."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import series  # noqa: E402

LAST = 1798739100
cases, red = 0, 0


def case(name, result, right):
    global cases, red
    fine = bool(right(result) if callable(right) else result == right)
    cases, red = cases + 1, red + (not fine)
    print("ok " if fine else "RED", name, "" if fine else repr(result)[:600], flush=True)


def rounds(held=0, now=1798700000, last=None, **more):
    """What series.py says when so many rounds are held, and more folders are there: round_7="LOST: x", round_7_not_begun_1="NOT BEGUN: x"."""
    folder = Path(tempfile.mkdtemp())
    for name, word in [(f"round-{n}", "HELD") for n in range(1, held + 1)] + [(k.replace("_", "-"), v) for k, v in more.items()]:
        (folder / name).mkdir()
        if word is not None:
            (folder / name / "word.txt").write_text(word + "\n")
    name, why = series.may(folder, now, last or LAST)
    return name or why


case("the first round", rounds(), "round-1")
case("at 12:30 UTC of the last day it may still begin", rounds(now=series.FIRST), "round-1")
case("a second later the series does not begin at all", rounds(now=series.FIRST + 1), lambda s: "does not begin any more" in s)
case("a series that has begun goes on then", rounds(3, now=series.FIRST + 1), "round-4")
case("also one whose first round did not begin", rounds(now=series.FIRST + 1, round_1_not_begun_1="NOT BEGUN: x"), "round-1")
case("no round begins after 17:45 UTC", rounds(3, now=LAST + 1), lambda s: "too late" in s)
case("the fiftieth", rounds(49), "round-50")
case("there is no fifty-first", rounds(50), "the series is over: 50 rounds are held")
for word in ("NOT HELD: x", "LOST: x", "NOT BEGUN: x", "", None):
    case(f"after {word or 'a round without a word'!r} nothing begins", rounds(6, round_7=word), lambda s: s.startswith("the series is over: round 7"))
case("a second start of a round that did not begin", rounds(6, round_7_not_begun_1="NOT BEGUN: x"), "round-7")
case("a third one", rounds(6, round_7_not_begun_1="NOT BEGUN: x", round_7_not_begun_2="NOT BEGUN: x"), "round-7")
case("no fourth one", rounds(6, round_7_not_begun_1="NOT BEGUN: x", round_7_not_begun_2="NOT BEGUN: x", round_7_not_begun_3="NOT BEGUN: x"), lambda s: "did not begin 3 times" in s)
case("a lost round cannot be put aside as one that did not begin", rounds(6, round_7_not_begun_1="LOST: x"), lambda s: "has another word: LOST" in s)
case("nor can one be left out", rounds(6, round_8="HELD"), lambda s: "do not follow" in s)
case("nor a start be left out", rounds(6, round_7_not_begun_2="NOT BEGUN: x"), lambda s: "do not follow" in s)

ROOM = Path(tempfile.mkdtemp())
for key in ("own", "other"):
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", ROOM / key], check=True)
PRINT = {key: subprocess.run(["ssh-keygen", "-lf", ROOM / f"{key}.pub"], capture_output=True, text=True).stdout.split()[1] for key in ("own", "other")}
SERVER = f"""case "$1 $3" in
  show*) echo "listener_address=192.0.2.1"; echo "login_file={ROOM}/own" ;;
  "ssh journalctl -q"*) echo "$3" >> asked.txt; cat journal.txt ;;
  *) exit 9 ;;
esac
"""
PLAYED = """import json, os, sys, time
from pathlib import Path
if sys.argv[1:] == ["may-begin"]:
    sys.exit(0)
out, its = Path(sys.argv[2]), json.loads(Path("play.json").read_text())
(out / "load").mkdir(parents=True)
(out / "looks").mkdir()
(out / "load/word.txt").write_text(its["load"] + " and more\\n")
if its["rows"] is not None:
    (out / "rounds.jsonl").write_text("".join(json.dumps(dict(crash=n + 1)) + "\\n" for n in range(its["rows"])))
if its["stopped"]:
    (out / "stopped.txt").write_text(its["stopped"] + "\\n")
Path(f"{out}.panics").write_text("1 A\\n" * its["panics"])
sys.exit(its["loop"])
"""
PANICS = "import sys, time\nopen(sys.argv[1], 'w').close()\ntime.sleep(60)\n"
COUNT = "import json, sys\nits = json.load(open('play.json'))\nprint(its['{0}'][1])\nsys.exit(its['{0}'][0])\n"


def pair(name="round-1", before=(), journal=("own", "own"), **more):
    """What pair.sh ends with, and its word."""
    folder = Path(tempfile.mkdtemp())
    for part in ("tests/metal", "tests/hundred", "tests/rounds/next", "state/metal-2"):
        (folder / part).mkdir(parents=True)
    for program in ("pair.sh", "word.sh", "series.py"):
        shutil.copy(HERE / program, folder)
    its = dict(loop=0, rows=2, panics=2, load="HELD", stopped="", second=(0, "HELD"), whole=(0, "whole"), third=(0, "HELD through 2"), repaired=(0, "HELD through 2")) | more
    for path, text in {"tests/metal/server.sh": SERVER, "round.py": PLAYED, "tests/hundred/panics.py": PANICS, "tests/hundred/count.py": COUNT.format("second"), "tests/rounds/next/whole.py": COUNT.format("whole"),
                       "third.py": COUNT.format("third"), "third-repaired.py": COUNT.format("repaired"), "play.json": json.dumps(its), "server.json": json.dumps(dict(last_begin=2**40)), "state/metal-2/console.txt": "",
                       "journal.txt": "".join(f"1.5 a sshd[1]: Accepted publickey for root from 192.0.2.9 port 1 ssh2: ED25519 {PRINT[k]}\n" for k in journal)}.items():
        (folder / path).write_text(text)
    for one, word in before:
        (folder / one).mkdir()
        (folder / one / "word.txt").write_text(word + "\n")
    done = subprocess.run(["bash", folder / "pair.sh", name], capture_output=True, text=True, env=os.environ | dict(AYW_STATE=str(folder / "state"), LAST="1", ORDER="1,0"), timeout=60)
    word = (folder / name / "word.txt").read_text().strip() if (folder / name / "word.txt").exists() else done.stdout.strip()
    return done.returncode, word, folder


series.FIRST = 2**40  # These tests may run after that day too.
only = lambda back: back[:2]
# The folder's own series.py has the real moment, so its first round is played with one before it that did not begin.
ONE = [("round-1-not-begun-1", "NOT BEGUN: x")]
case("a round that is held", only(pair(before=ONE)), (0, "HELD"))
case("a login with another key while it ran", only(pair(before=ONE, journal=("own", "other", "own"))), lambda b: b[0] == 1 and b[1].startswith("NOT HELD: 1 logins that were not"))
back = pair(before=ONE, journal=())
case("a journal without any login: the word stays, and it is written down", (back[:2], "NOT KNOWN" in (back[2] / "round-1/logins.txt").read_text()), ((0, "HELD"), True))
case("the journal is asked from the begin of the round on", "--since=@1" in (back[2] / "asked.txt").read_text(), True)
case("another key does not make a lost round better", only(pair(before=ONE, journal=("own", "other"), third=(0, "LOST panic 2"))), lambda b: b[0] == 1 and b[1].startswith("LOST"))
case("one crash only in rounds.jsonl", only(pair(before=ONE, rows=1)), lambda b: b[0] == 1 and b[1].startswith("NOT HELD: the loop 1"))
case("no rounds.jsonl", only(pair(before=ONE, rows=None)), lambda b: b[0] == 1 and b[1].startswith("NOT HELD: the loop 1"))
case("a third counter that says held and ends with 1", only(pair(before=ONE, third=(1, "HELD through 2"))), lambda b: b[0] == 1 and "it ended with 1" in b[1])
case("the repaired counter decides nothing", only(pair(before=ONE, repaired=(1, "LOST panic 1"))), (0, "HELD"))
case("before any crash", only(pair(before=ONE, loop=2, rows=None, panics=0, stopped="NOT BEGUN 12:00 UTC: x", second=(2, "x"), third=(0, "NOT KNOWN"))), (3, "NOT BEGUN: 12:00 UTC: x"))
case("a round out of its turn is not begun", only(pair("round-3", before=[("round-1", "HELD")])), (4, "the next round is round-2"))
case("nor one after a lost one", only(pair("round-2", before=[("round-1", "LOST: x")])), (4, "the series is over: round 1 is LOST"))
print(f"{cases} cases, {red} RED")
sys.exit(bool(red))
