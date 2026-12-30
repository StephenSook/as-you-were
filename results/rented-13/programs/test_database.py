#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""bench.py, beside.py and database-checks.sh with two real Postgres on this computer: test_database.py <the folder with postgres, initdb and pgbench>

The crash is played: what goes on is stopped for 3 seconds and let go again, and what is not kept is killed and started anew from its files."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE, BIN, ROOM = Path(__file__).resolve().parent, Path(sys.argv[1]).resolve(), Path(tempfile.mkdtemp())
os.environ.update(PATH=f"{BIN}:{os.environ['PATH']}", MOST="40", BEFORE="5", SECONDS_EACH="2", LC_ALL="C.UTF-8")
PORTS, AT, cases, red = dict(kept="5541", plain="5542"), {}, [], 0
MOMENTS = ROOM / "server.json"
os.environ["SERVER_JSON"] = str(MOMENTS)
MOMENTS.write_text(json.dumps(dict(last_begin=time.time() + 7200, last_order=time.time() + 7200)))
# beside.py orders no crash before all 50 rounds are held, so it is played from a place that has them.
PLACE = ROOM / "programs"
for number in range(1, 51):
    (PLACE / f"round-{number}").mkdir(parents=True)
    (PLACE / f"round-{number}" / "word.txt").write_text("HELD\n")
(ROOM / "rented-13-series.txt").write_text("".join(f"2026-12-30T05:00:00Z round-{n} begins\n2026-12-30T05:00:00Z round-{n} ended: HELD\n" for n in range(1, 51)))
for program in ("beside.py", "series.py"):
    shutil.copy(HERE / program, PLACE)
WHOLE = "ended with 0\nTHE DATABASE'S OWN CHECKS FIND NOTHING\n"


def case(name, result, right):
    global red
    fine = bool(right(result) if callable(right) else result == right)
    red += not fine
    cases.append(name)
    print("ok " if fine else "RED", name, "" if fine else repr(result)[:700], flush=True)


def start(name):
    return f"postgres -D {AT[name]} -p {PORTS[name]} -k {ROOM} -c listen_addresses=127.0.0.1 >> {AT[name]}.log 2>&1 &"


def fresh():
    """Two new Postgres. The files of the ones before stay."""
    stop()
    for name in PORTS:
        AT[name] = Path(tempfile.mkdtemp(dir=ROOM)) / name
        subprocess.run(["initdb", "-U", "postgres", "-A", "trust", "--data-checksums", "-D", AT[name]], check=True, stdout=subprocess.DEVNULL)
        subprocess.Popen(["bash", "-c", start(name)])
    for port in PORTS.values():
        subprocess.run(["bash", "-c", f"for _ in $(seq 100); do pg_isready -qh {ROOM} -p {port} && exit 0; sleep 0.1; done; exit 1"], check=True)


def group(name):
    """This Postgres and all that it started, by their numbers."""
    return f"$(head -1 {AT[name]}/postmaster.pid) $(pgrep -P $(head -1 {AT[name]}/postmaster.pid))"


def stop():
    for name in AT:
        subprocess.run(["bash", "-c", f"kill -9 {group(name)}"], stderr=subprocess.DEVNULL)


def goes_on(name):
    return f"p=\"{group(name)}\"; kill -STOP $p; sleep 3; kill -CONT $p"


def anew(name):
    return f"kill -9 {group(name)}; sleep 3; {start(name)}"


def judged(folder):
    done = subprocess.run([sys.executable, PLACE / "beside.py", "judge", folder], capture_output=True, text=True)
    return done.returncode, done.stdout


def played(number, **what):
    """The folder of a round, and what the judge says."""
    fresh()
    folder = ROOM / f"round-{number}"
    folder.mkdir()
    for name, port in PORTS.items():
        (folder / f"{name}.where").write_text(f"127.0.0.1 {port}\n")
        (folder / f"{name}-checks.txt").write_text(WHOLE)  # What the checks say of a real one stands further down
    order = ["bash", "-c", " & ".join(f"({one(name)})" for name, one in what.items()) + "; wait"] if what else []
    subprocess.run([sys.executable, PLACE / "beside.py", "play", folder, *order], check=True)
    return folder, judged(folder)


def changed(folder, name, what, change):
    """A copy of a round in which one event of one machine is another one."""
    copy = Path(tempfile.mkdtemp(dir=ROOM)) / "copy"
    shutil.copytree(folder, copy)
    events = [json.loads(line) for line in (copy / f"{name}.jsonl").read_text().splitlines()]
    events = [change(e) if e["what"] == what else e for e in events]
    (copy / f"{name}.jsonl").write_text("".join(json.dumps(e) + "\n" for e in events if e))
    return judged(copy)


def last(back):
    return back[0], back[1].strip().splitlines()[-1]


try:
    case("nothing is crashed: both went on", last(played(1)[1]), (0, "BOTH WENT ON, NOTHING WAS CRASHED"))
    folder, back = played(2, kept=goes_on, plain=anew)
    case("one goes on and the other one starts anew: as said", last(back), (0, "BOTH AS SAID"))
    print(back[1], end="")
    facts = {line.split(":")[0]: json.loads(line[line.index("{"):]) for line in back[1].splitlines() if "{" in line}
    case("the silence of the kept one is the 3 seconds, and no connection of it ended", facts["kept"], lambda f: 3 <= f["longest_silence_s"] < 5 and f["connections_ended"] == 0)
    case("the other one lost both connections and the open row, and no confirmed number", facts["plain"], lambda f: (f["connections_ended"], f["open_row_is_there"], f["missing"]) == (2, False, 0))
    case("no address is in the files that are kept", any("127.0.0.1" in p.read_text() for p in folder.glob("*.jsonl")), False)
    case("both commits were sent after a second of silence", [facts[name]["silent_before_the_commit_s"] >= 1 for name in PORTS], [True, True])
    case("a commit that was sent before the silence is told", changed(folder, "plain", "COMMIT is sent", lambda e: e | dict(at=e["at"] - 1.5)), lambda b: b[0] == 1 and "SENT TOO EARLY: plain" in b[1])
    for text, what in (("", "say nothing"), ("ended with 1\nTHE DATABASE'S OWN CHECKS FIND SOMETHING\n", "find something")):
        copy = Path(tempfile.mkdtemp(dir=ROOM)) / "copy"
        shutil.copytree(folder, copy)
        (copy / "kept-checks.txt").write_text(text)
        case(f"Postgres's own checks {what}: not as said", last(judged(copy)), (1, "NOT AS SAID"))
    copy = Path(tempfile.mkdtemp(dir=ROOM)) / "copy"
    shutil.copytree(folder, copy, ignore=shutil.ignore_patterns("plain-checks.txt"))
    case("the checks of one are not there: not as said", last(judged(copy)), (1, "NOT AS SAID"))
    gone = lambda e: e | dict(numbers=e["numbers"][:5] + e["numbers"][6:])
    case("a confirmed number is missing in the kept one", changed(folder, "kept", "at the end", gone), lambda b: b[0] == 1 and "CONFIRMED NUMBERS ARE MISSING: kept" in b[1])
    case("so too in the other one, and it is not called as said", changed(folder, "plain", "at the end", gone), lambda b: b[0] == 1 and "CONFIRMED NUMBERS ARE MISSING: plain" in b[1] and "NOT AS SAID" in b[1])
    case("another process answers the open transaction", last(changed(folder, "kept", "after", lambda e: e | dict(row=[re.sub(r"\|\d+\|", "|1|", e["row"][0], count=1)]))), (1, "NOT AS SAID"))
    case("the commit has no answer", last(changed(folder, "kept", "COMMIT", lambda e: None)), (1, "NOT AS SAID"))
    case("there is no answer at the end, and nothing is said of its commit", changed(folder, "plain", "at the end", lambda e: None), lambda b: b[0] == 1 and "plain: NOT KNOWN" in b[1] and "TOO EARLY" not in b[1] and b[1].strip().endswith("NOT AS SAID"))
    case("the kept one starts anew too: not as said", last(played(3, kept=anew, plain=anew)[1]), (1, "NOT AS SAID"))
    case("the one that is not kept goes on: not as said", last(played(4, kept=goes_on, plain=goes_on)[1]), (1, "NOT AS SAID"))
    fresh()
    folder = ROOM / "round-6"
    folder.mkdir()
    for name, port in PORTS.items():
        (folder / f"{name}.where").write_text(f"127.0.0.1 {port}\n")
    done = subprocess.run([sys.executable, PLACE / "beside.py", "play", folder, "touch", ROOM / "ordered"], capture_output=True, text=True, env=os.environ | dict(BEFORE="0.3"))
    case("before each machine has confirmed enough numbers no crash is ordered", (done.returncode, done.stdout.startswith("no crash is ordered"), (ROOM / "ordered").exists()), (5, True, False))
    MOMENTS.write_text(json.dumps(dict(last_begin=time.time() + 7200, last_order=time.time() - 1)))
    case("too late for the order: nothing is ordered, and it is not begun", last(played(5, kept=goes_on, plain=anew)[1]), lambda b: b == (3, "NOT BEGUN: it was too late for the order"))
    MOMENTS.write_text(json.dumps(dict(last_begin=time.time() - 1, last_order=time.time() + 7200)))
    case("too late for a round: nothing is asked of the machines", subprocess.run([sys.executable, PLACE / "beside.py", "play", ROOM / "none", "true"], capture_output=True, text=True), lambda b: (b.returncode, b.stdout.strip()) == (4, "no round begins any more"))

    fresh()
    os.environ["INSIDE"] = f"env PGHOST={ROOM} PGPORT={PORTS['kept']}"

    def bench(*words):
        if words[0] == "run":  # On a server each of the three has a machine of its own, and so a folder of its own
            os.environ["AT"] = f"{words[1]}-in-the-machine"
            Path(os.environ["AT"]).mkdir(exist_ok=True)
        return subprocess.run([sys.executable, HERE / "bench.py", *map(str, words)], capture_output=True, text=True)

    arms = [ROOM / name for name in ("c-ours-1", "c-makers", "c-ours-2")]
    case("pgbench: three arms are played", [(b.returncode, b.stderr[-300:]) for b in (bench("run", arm, "any") for arm in arms)], [(0, "")] * 3)
    case("the same machine is not measured twice", bench("run", arms[0], "any"), lambda b: b.returncode == 1 and "measured before" in b.stderr)
    rows = [json.loads(line) for line in (arms[0] / "runs.jsonl").read_text().splitlines()]
    case("six runs, one client and 8 in turn", [(r["clients"], r["run"]) for r in rows], [(1, 1), (8, 1), (1, 2), (8, 2), (1, 3), (8, 3)])
    case("average, 99 of 100 and the longest one are in their order", all(r["average_ms"] <= r["p99_ms"] <= r["longest_ms"] for r in rows), True)
    whole = bench("table", *arms)
    # The table is not printed: it is three times the same Postgres on a busy computer for 2 s a run, and no price of anything.
    case("the table has six rows and two numbers", (whole.returncode, len(re.findall(r"^\| [18] \|", whole.stdout, re.M)), whole.stdout.count("times the transactions of mine")), (0, 6, 2))

    def word(theirs, before, after):
        """What the table says of these transactions a second, with both levels alike."""
        made = [Path(tempfile.mkdtemp(dir=ROOM)) / arm.name for arm in arms]
        for folder, tps in zip(made, (before, theirs, after)):
            folder.mkdir()
            (folder / "runs.jsonl").write_text("".join(json.dumps(dict(clients=c, run=n + 1, tps=tps[n], average_ms=1, p99_ms=1, longest_ms=1)) + "\n" for n in range(3) for c in (1, 8)))
        return bench("table", *made).stdout.splitlines()[-1].split(". ")[-1]

    case("each of theirs is above all of mine", word([200, 210, 220], [100, 110, 120], [101, 111, 121]), "more in each of their three runs than in any of my six")
    case("each of theirs is below all of mine", word([80, 81, 82], [100, 110, 120], [101, 111, 121]), "fewer in each of their three runs than in any of my six")
    case("one of theirs lies among mine", word([115, 210, 220], [100, 110, 120], [101, 111, 121]), lambda s: s.startswith("NOT SEEN"))
    case("each is above, but by less than 3 of 100", word([102, 102.1, 102.2], [100, 100.1, 100.2], [100, 100.1, 100.2]), lambda s: s.startswith("NOT SEEN"))
    case("mine before and mine after are farther apart", word([200, 201, 202], [50, 51, 52], [190, 191, 192]), lambda s: s.startswith("NOT SEEN"))
    case("without an arm there is no number", bench("table", *arms[:2]), lambda b: b.returncode == 1 and "NO NUMBER" in b.stdout)
    (arms[2] / "runs.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows[:5]))
    case("nor with an arm that has no runs", bench("table", *arms[:2], ROOM / "c-ours-3"), lambda b: b.returncode == 1 and "c-ours-3 is not whole" in b.stdout)
    case("nor with a run missing", bench("table", *arms), lambda b: b.returncode == 1 and "c-ours-2 is not whole" in b.stdout)
    sys.path.insert(0, str(HERE))
    import bench as its  # noqa: E402
    said = (arms[0] / "1-clients-1.txt").read_text()

    def refused(text, longest):
        try:
            its.read(text, longest)
        except SystemExit as error:
            return str(error)
        return "taken"

    n = rows[0]["transactions"]
    case("a run is read", refused(said, f"{n} 1 2"), "taken")
    case("a failed transaction is refused", refused(said.replace("failed transactions: 0", "failed transactions: 1"), f"{n} 1 2"), lambda s: s.startswith("1 transactions failed"))
    case("a log with fewer lines is refused", refused(said, f"{n - 1} 1 2"), lambda s: "are in the log" in s)

    # The database's own checks, as they are asked of both machines after the crash
    def checks():
        return subprocess.run(["bash", HERE / "database-checks.sh"], capture_output=True, text=True, env=os.environ | dict(PGHOST=str(ROOM), PGPORT=PORTS["kept"]))

    case("the database's own checks find nothing in a whole one", checks(), lambda b: (b.returncode, b.stdout.strip().splitlines()[-1]) == (0, "THE DATABASE'S OWN CHECKS FIND NOTHING"))
    asked = ["psql", "-XAt", "-h", str(ROOM), "-p", PORTS["kept"], "-U", "postgres", "-c", "CHECKPOINT", "-c", "SELECT pg_relation_filepath('pgbench_accounts')"]
    path = subprocess.run(asked, capture_output=True, text=True).stdout.split()[-1]
    with (AT["kept"] / path).open("r+b") as file:
        file.seek(8192 * 3000 + 4000)
        old = file.read(1)
        file.seek(8192 * 3000 + 4000)
        file.write(bytes([old[0] ^ 1]))
    case("one bit changed in the file of a table is found", checks(), lambda b: b.returncode == 1 and "FIND SOMETHING" in b.stdout)
finally:
    stop()
print(f"{len(cases)} cases, {red} RED")
sys.exit(bool(red))
