#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""series.py, pair.sh with all the programs around it played, and what beside.py wants before its order. It needs Bash and ssh-keygen, and no server."""
import fcntl
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import types

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.dont_write_bytecode = True
import series  # noqa: E402

LAST, DAY = 1798739100, "2026-12-30T05:00:00Z"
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
        (folder.parent / "rented-13-series.txt").write_text(lines)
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
HELD = [(f"round-{n}", "HELD") for n in range(1, 51)]

# What an outside reading had named in the programs of cc1fa51f6, each seen red with those first
back = pair(kill=True)
case("(1) ended by force while the logins are read: there is no word", (back[0], (back[2] / "round-1/word.txt").exists()), (-9, False))
case("a pair.sh that ends before it comes to the logins does not hold these tests up", only(pair("round-2", kill=True)), lambda b: b[0] == 4 and "did not come to the logins" in b[1])
case("(1) and no other round begins", only(pair("round-2", folder=back[2])), lambda b: b[0] == 4 and "round-1 has begun, and its word is missing" in b[1])
case("(2) a foreign login, and none of the server that asks in the journal", only(pair(after=("other",))), lambda b: b[0] == 1 and b[1].startswith("NOT HELD: 1 login"))
case("(2) a foreign login, and the journal could not be read to its end", only(pair(after=("other",), code="1")), lambda b: b[0] == 1 and b[1].startswith("NOT HELD: 1 login"))
case("(2) only the first reading of the journal has the foreign login, and it broke off", only(pair(after=("other",), code="1", later=OWN)), lambda b: b[0] == 1 and b[1].startswith("NOT HELD: 1 login"))
case("(3) the server's clock is 40 seconds behind, so a login of the round seems older than those before it", only(pair(after=(*OWN, line("other", -240)))), lambda b: b[0] == 1 and b[1].startswith("NOT HELD: 1 login"))
case("(3) a login with another key right before the round is not one of the round", only(pair(before=[line("other", -203), line("own", -202)])), (0, "HELD"))
case("(4) the folder of a round is there, and the ledger is not", only(pair("round-2", folder=place(HELD[:1]))), lambda b: b[0] == 4 and "do not say the same" in b[1])
case("(4) a lost round's folder was taken away, and the ledger knows it", only(pair("round-1", folder=place(lines=ledger(("round-1", "LOST"))))), (4, "the series is over: round-1 is LOST"))
case("(4) the ledger is shorter than the folders show", only(pair("round-3", folder=place(HELD[:2], ledger(*HELD[:1])))), lambda b: b[0] == 4 and "do not say the same" in b[1])
case("(6) a lost round beside a held one, with a zero before its number", only(pair("round-2", folder=place([("round-1", "HELD"), ("round-01", "LOST")], ledger(*HELD[:1])))), (4, "round-01 is no name of a round"))
case("(6) a start with a zero before its number", only(pair(folder=place([("round-1-not-begun-1", "NOT BEGUN"), ("round-1-not-begun-01", "NOT BEGUN")], ledger(("round-1", "NOT BEGUN"))))), (4, "round-1-not-begun-01 is no name of a round"))
case("(7) round 0 does not make a series that has begun", only(pair(folder=place([("round-0-not-begun-1", "NOT BEGUN")], first=1))), (4, "round-0-not-begun-1 is no name of a round"))
case("(7) a first start whose time is too late is none", only(pair(folder=place([("round-1-not-begun-1", "NOT BEGUN")], ledger(("round-1", "NOT BEGUN")), first=1))), lambda b: b[0] == 4 and "began too late" in b[1])

# What a third reading had named in the programs of a50c1ac67, each seen red with those first
file = lambda back: (back[2] / "round-1/logins.txt").read_text()
back = pair()
case("(1) the journal has the lines from before the round, and own logins in each part of it", (back[:2], "CONTINUITY HELD" in file(back), "NOT KNOWN" in file(back)), ((0, "HELD"), True, False))
back = pair(after=OWN[1:])
case("(1) the own logins before the first crash are lost: HELD stays, and the file says that it is not known", (back[:2], "NOT KNOWN: no login of the server that asks before crash 1" in file(back)), ((0, "HELD"), True))
back = pair(after=(OWN[0], OWN[2]))
case("(1) those between the two crashes", (back[:2], "NOT KNOWN: no login of the server that asks before crash 2" in file(back)), ((0, "HELD"), True))
back = pair(before=[line("own", -205), line("own", -200)], lost=True)
case("(1) a line from before the round is lost", (back[:2], "NOT KNOWN: 1 of 2 lines from before the round" in file(back)), ((0, "HELD"), True))
back = pair(after=OWN[:1] + ["other"])
case("(1) a journal with a gap and a foreign login: not held", (back[:2][0], back[1][:17], "NOT KNOWN" in file(back)), (1, "NOT HELD: 1 login", True))


def held_up(what, lines, folders=()):
    """Another one has the ledger: this has to wait for it, and then to go on."""
    folder = place(folders, lines)
    book = folder.parent / "rented-13-series.txt"
    with book.open("a") as other:
        fcntl.flock(other, fcntl.LOCK_EX)
        it = subprocess.Popen([sys.executable, "-B", folder / "series.py", what, "round-1"], stdout=subprocess.DEVNULL)
        time.sleep(1.5)
        waits = it.poll() is None and book.read_text() == lines
    return waits, it.wait(timeout=20), book.read_text().count("\n") - lines.count("\n")


case("a word for a round that did not begin", held_up("ended", "", [("round-1", "HELD")]), (True, 1, 0))
case("(2) the begin waits while another one writes in the ledger", held_up("begins", ""), (True, 0, 1))
case("(2) so does the word", held_up("ended", ledger(("round-1", "")), [("round-1", "HELD")]), (True, 0, 1))


def late_begin():
    """The last second is asked for, and the clock goes on before the line is written."""
    folder, clock = place(lines=""), iter(range(series.FIRST, series.FIRST + 10))
    real, series.time = series.time, types.SimpleNamespace(time=lambda: next(clock), strftime=time.strftime, gmtime=lambda at=None: time.gmtime(next(clock) if at is None else at))
    was = series.HERE, series.LEDGER
    series.HERE, series.LEDGER = folder, folder.parent / "rented-13-series.txt"
    try:
        return series.main("begins", "round-1"), series.LEDGER.read_text()
    finally:
        series.time, (series.HERE, series.LEDGER) = real, was


case("(3) the time in the ledger is the one that was held against the last moment", late_begin(), lambda b: not b[0] and b[1] == time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(series.FIRST)) + " round-1 begins\n")
for name in ("round-1.old", "round-1.panics.old", "Round-1", "old-round-1", "round_1"):
    case(f"(4) a folder {name} beside the rounds", only(pair("round-1", folder=place([(name, "LOST")], ""))), (4, f"{name} is no name of a round"))
folder = place(lines="")
(folder / "round-1.said").touch()
case("(4) what pair.sh itself puts there does not stand in the way", only(pair("round-1", folder=folder)), (0, "HELD"))

FALSE_PSQL = """#!/usr/bin/env python3
import os, sys
for line in sys.stdin:
    line = line.strip()
    if line.startswith("\\\\echo"):
        print(line.split("'")[1], flush=True)
    elif "INSERT INTO number" in line:
        if os.environ.get("REFUSE"):
            sys.exit(3)
        print(line.split("(")[1].split(")")[0], flush=True)
    elif "FROM note" in line:
        print("before the crash|1|2|3|then", flush=True)
"""
(ROOM / "psql").write_text(FALSE_PSQL)
(ROOM / "psql").chmod(0o755)


def beside(folder, before="4", **more):
    """What beside.py ends with, what it says, and whether the crash was ordered. psql is played."""
    its = folder / "both-1"
    its.mkdir()
    for name in ("kept", "plain"):
        (its / f"{name}.where").write_text("192.0.2.1 1\n")
    done = subprocess.run([sys.executable, "-B", folder / "beside.py", "play", its, "touch", folder / "ordered"], capture_output=True, text=True, timeout=120, env=os.environ | dict(PATH=f"{ROOM}:{os.environ['PATH']}", BEFORE=before, MOST="3") | more)
    return done.returncode, done.stdout.strip(), (folder / "ordered").exists()


case("(5) part 4 orders no crash when nothing says that the 50 rounds were held", beside(place()), lambda b: b[0] == 4 and "no crash is ordered" in b[1] and not b[2])
case("(5) nor after 49", beside(place(HELD[:49], ledger(*HELD[:49]))), lambda b: b[0] == 4 and "no crash is ordered" in b[1] and not b[2])
case("(5) nor when the ledger has 50 and a folder is missing", beside(place(HELD[:49], ledger(*HELD))), lambda b: b[0] == 4 and "no crash is ordered" in b[1] and not b[2])
case("after 50 it does", beside(place(HELD, ledger(*HELD))), lambda b: b[2])
case("(8) numbers that were sent and not confirmed do not count", beside(place(HELD, ledger(*HELD)), before="6", REFUSE="1"), lambda b: b[0] == 5 and "[0, 0]" in b[1] and not b[2])

# pair.sh
back = pair()
case("a round that is held", only(back), (0, "HELD"))
case("the ledger has its begin and its word, each with its time", [l.split(" ", 1)[1] for l in (back[2].parent / "rented-13-series.txt").read_text().splitlines()], ["round-1 begins", "round-1 ended: HELD"])
case("the next one goes on from there", only(pair("round-2", folder=back[2])), (0, "HELD"))
case("no address and no fingerprint is in the file with the logins", [w in (back[2] / "round-1/logins.txt").read_text() for w in ("192.0.2.9", PRINT["own"], "Accepted publickey for root from (address)")], [False, False, True])
back = pair(after=(*OWN, "other"))
case("a login with another key while it ran", only(back), lambda b: b[0] == 1 and b[1].startswith("NOT HELD: 1 login"))
case("it is named in the file, without its fingerprint", ("(ANOTHER KEY)" in (back[2] / "round-1/logins.txt").read_text(), PRINT["other"] in (back[2] / "round-1/logins.txt").read_text()), (True, False))
back = pair(after=())
case("a journal without any login of the round: the word stays, and it is written down", (back[:2], "NOT KNOWN" in (back[2] / "round-1/logins.txt").read_text()), ((0, "HELD"), True))
back = pair(before=[])
case("when the logins cannot be read before the round, it does not begin", (back[0], (back[2] / "round-1").exists(), (back[2].parent / "rented-13-series.txt").read_text()), (2, False, ""))
case("another key does not make a lost round better", only(pair(after=(*OWN, "other"), third=(0, "LOST panic 2"))), lambda b: b[0] == 1 and b[1].startswith("LOST"))
case("one crash only in rounds.jsonl", only(pair(rows=1)), lambda b: b[0] == 1 and b[1].startswith("NOT HELD: the loop 1"))
case("no rounds.jsonl", only(pair(rows=None)), lambda b: b[0] == 1 and b[1].startswith("NOT HELD: the loop 1"))
case("a third counter that says held and ends with 1", only(pair(third=(1, "HELD through 2"))), lambda b: b[0] == 1 and "it ended with 1" in b[1])
case("the repaired counter decides nothing", only(pair(repaired=(1, "LOST panic 1"))), (0, "HELD"))
back = pair(loop=2, rows=None, panics=0, stopped="NOT BEGUN 12:00 UTC: x", second=(2, "x"), third=(0, "NOT KNOWN"))
case("before any crash", only(back), (3, "NOT BEGUN: 12:00 UTC: x"))
case("its next start waits until its folder has another name", only(pair("round-1x", folder=back[2])), lambda b: b[0] == 4 and "do not say the same" in b[1])
(back[2] / "round-1").rename(back[2] / "round-1-not-begun-1")
case("and then it begins", only(pair("round-1", folder=back[2])), (0, "HELD"))
case("a round out of its turn is not begun", only(pair("round-3", folder=place(HELD[:1], ledger(*HELD[:1])))), (4, "the next round is round-2"))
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
    name, why = series.may(folder, folder.parent / "rented-13-series.txt", now, LAST)
    return name or why


FIRST, NOT = series.FIRST, ("round-7", "NOT BEGUN")
case("the first round", rounds(), "round-1")
case("at 12:30 UTC of the last day it may still begin", rounds(now=FIRST), "round-1")
case("a second later the series does not begin at all", rounds(now=FIRST + 1), lambda s: "does not begin any more" in s)
case("a series that has begun goes on then", rounds(HELD[:3], now=FIRST + 1), "round-4")
case("also one whose first round did not begin", rounds([("round-1", "NOT BEGUN")], now=FIRST + 1), "round-1")
case("no round begins after 17:45 UTC", rounds(HELD[:3], now=LAST + 1), lambda s: "too late" in s)
case("the fiftieth", rounds(HELD[:49]), "round-50")
case("there is no fifty-first", rounds(HELD), "the series is over: 50 rounds are held")
for word in ("NOT HELD", "LOST"):
    case(f"after {word} nothing begins", rounds(HELD[:6] + [("round-7", word)]), f"the series is over: round-7 is {word}")
case("after a round without a word nothing begins", rounds(HELD[:6] + [("round-7", "")]), lambda s: "round-7 has begun, and its word is missing" in s)
case("a second start of a round that did not begin", rounds(HELD[:6] + [NOT]), "round-7")
case("a third one", rounds(HELD[:6] + [NOT] * 2), "round-7")
case("no fourth one", rounds(HELD[:6] + [NOT] * 3), "the series is over: round-7 did not begin 3 times")
case("a round that was left out", rounds(HELD[:6] + [("round-8", "HELD")]), lambda s: "round-8 stands in the ledger in the place of round-7" in s)
case("a round after the lost one", rounds(HELD[:6] + [("round-7", "LOST"), ("round-8", "HELD")]), "the series is over: round-7 is LOST")
folder = place(HELD[:1], ledger(*HELD[:1]) + "something else\n")
case("another line in the ledger", series.may(folder, folder.parent / "rented-13-series.txt", 1798700000, LAST)[1], lambda s: "no line of this ledger" in s)
print(f"{cases} cases, {red} RED")
sys.exit(bool(red))
