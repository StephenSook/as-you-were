#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""One crash of a real server at a moment that was public before. It runs on the server that asks, and the programs of the round are those of
results/rented-13, unchanged. frozen.txt has their sums.

  slot.py play <slot>    plays the round of this slot of site/live-plan.json, for example 2027-01-01T12:00:00Z
  slot.py all            plays each slot that is still to come, one after the other, until the last one or until a stop

What it needs:
  LIVE         the folder of now.py. What a round leaves goes into rounds/round-<n> there, and each refusal into refused.jsonl
  PROGRAMS     the folder of round.py, with server.json filled in, and with RAISE and TREE
  AYW_STATE    the folder of tests/metal/server.sh, whose server 2 is the one that crashes
  READY        a script that gives the server a usual start, takes the machines of the round before away, and ends with 0 when both are done
  OWN_NAME     the hash of the server's own name, as `private.py own` prints it
  PRIVATE_HASHES  the hashes of the words that may stand nowhere, as private.py makes them. The words themselves never lie on this server

Before a crash is ordered all of this has to be so. If not, nothing is crashed:
  - The slot is in the plan, it is between LEAD and LATEST seconds before it, and the page has not come to its end.
  - This slot was not begun before. It is never begun twice, whatever became of it.
  - No stop rule holds (now.py).
  - The hashes of the private words can be read. Without them nothing could be told of the round.
  - My computer, which signs the logins on the server's console, has answered within the last two minutes. Without the console nobody could see what
    the server says while it dies.
  - No other slot.py plays. A lock says so, and the program of the round has it too.
  - The programs have the sums of frozen.txt, and the server says that it is protected. When one of these two is not so, that is a safety check
    that failed, and no slot after it is played either.
From the first look to the order it can take 40 minutes. So the stop rules, my computer and the hashes are asked again (`still`) when the round is
ready and right before its program starts, and one.py asks them once more right before the order. It orders nothing either when this program or its
look at the console has ended by then. A system without locks or pidfds cannot say all that, so nothing is played on one.

As soon as the round's program has ended, and before anything else, `another` asks whether there may ever be another crash. Every doubt says no:
errors of the hardware, a port that was open to others or of which that is not known, a program that a signal ended or that took too long, and
one that ended without its own last line or was told to end, a look at the console that ended before the round, a counter that broke off or took too
long, a server that was not protected or had another build when the round asked again, and an order that was sent without a panic that anybody saw. So
does all that breaks here after the round began, and a private word on the console. Then no slot is played any more, and now.json says
why. Nothing takes that back but a person.

Then all three counters count, and `word` gives the word by the rules of word.sh of results/rented-13, with one crash in the place of two. There a
person looks at the files before the word is public. Here news.outcome does that: a loss that they show is LOST, also when something broke here.
Exit code: 0 HELD, 1 NOT HELD or LOST, 3 NOT BEGUN, 4 refused, 5 my computer does not sign, 6 stopped."""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import time

try:
    import fcntl
except ImportError:  # Windows has none. Most of the tests run there too, with a stand-in.
    fcntl = None

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import news  # noqa: E402
import now  # noqa: E402
import plan  # noqa: E402
import private  # noqa: E402

FROZEN, ONE = HERE / "frozen.txt", HERE / "one.py"
clock, sleep = time.time, time.sleep
BASH = "bash"
# In seconds. Before the slot: when its round is made ready at the earliest and at the latest, and when round.py begins, which needs about 30 s
# for its machines. After it: the last moment for the order.
LEAD, LATEST, BEGIN, LATE = 1200, 600, 150, 1200
# So long the usual start, the server's yes and each counter may take. LONGEST: so long after the last moment for its order a round may still run.
# GRACE: a round that took too long is told to end and has this time to put away what it made. Then it is ended with all that it started. All of
# them together end before now.OVER. For comparison: on the server of results/rented-13 a restart alone took 276 and 271 s (install/steps.tsv), and
# in results/rented-12 the last answer came 109 s after the panic at most.
START, YES_IN, LONGEST, GRACE, COUNTS = 900, 240, 720, 300, 120
LOCK = None  # The file with the lock, as long as this program plays.
PORT = "port-not-known.txt"  # one.py has it in the folder of the round as long as it is not known for whom a port is open.
UNSAFE = (("the server is not protected before crash", "protected"), ("another build runs there", "programs"))  # real.py says so and orders nothing.
LAST_LINE = re.compile(r"^\d+ of 1 rounds, ", re.M)  # The loop says it at its end, whatever the end was.
STATUS, YES = 'raise status 2>&1; echo "status $?"', "protected against a crash of this server's Linux: yes"


class No(Exception):
    """This slot is not played, and nothing was begun."""
    code = 4


@contextlib.contextmanager
def alone(live):
    """Nobody else plays as long as this lasts. The lock goes with the last program that has the file open, so when this one is killed and its round
    still runs, no other one begins."""
    global LOCK
    if fcntl is None:
        raise No("this system has no locks for programs, so nothing is played on it")
    with (live / "slot.lock").open("w") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise No("another slot.py plays, or a round that it began still runs") from None
        LOCK = file
        try:
            yield
        finally:
            LOCK = None


def kept(*more):
    """What a program gets with which it keeps the lock, and these files too."""
    files = (*((LOCK.fileno(),) if LOCK else ()), *more)
    return dict(pass_fds=files) if files else {}


@contextlib.contextmanager
def ends_of(looks):
    """Two files that become readable when this program or its look at the console ends, however that comes. one.py asks them right before the order."""
    if not hasattr(os, "pidfd_open"):
        raise NotBegun("this system does not tell when a program ends")
    files = []
    try:
        for number in (os.getpid(), looks.pid):
            files.append(os.pidfd_open(number))
        yield tuple(files)
    finally:
        for file in files:
            os.close(file)


class Paused(No):
    code = 5


class Stopped(No):
    code = 6


class NotBegun(Exception):
    """The round broke off before its crash was ordered."""


class Unsafe(Exception):
    """A safety check failed. Its word is the name of one of now.SAFETY."""


def wait(until):
    while (left := until - clock()) > 0:
        sleep(min(left, 30))


def run(words, folder, seconds, to=None, grace=10, **more):
    """Runs a program there, and ends it when it takes too long. Its code, 124 then, and what it said."""
    with (to or Path(os.devnull)).open("wb") as out:
        program = subprocess.Popen(list(map(str, words)), cwd=folder, stdin=subprocess.DEVNULL, stdout=out if to else subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True, **more)
        try:
            said = program.communicate(timeout=seconds)[0]
            return program.returncode, (said or b"").decode(errors="replace")
        except subprocess.TimeoutExpired:
            return 124, ""
        finally:
            if program.poll() is None:
                end(program, grace)


def end(program, grace):
    """Tells it alone to end first, so that it can put away what it made. After so many seconds it is ended, with all that it started."""
    try:
        program.terminate()
        program.wait(grace)
    except subprocess.TimeoutExpired:
        pass
    finally:
        try:
            os.killpg(program.pid, signal.SIGKILL) if hasattr(os, "killpg") else program.kill()
        except ProcessLookupError:
            pass  # Nothing of it runs any more.
        program.wait()


# ---- What has to be so before a crash.

def may(slot, live, its_plan):
    """The number of this slot when its round may begin now."""
    if slot not in its_plan["slots"]:
        raise No("this moment is not in the plan")
    number, at = its_plan["slots"].index(slot) + 1, clock()
    before = plan.seconds(slot) - at
    if why := now.stopped(now.rounds(live, its_plan, at), live):
        raise Stopped(f"the crashes have ended: {why}")
    if at >= plan.seconds(its_plan["ends_utc"]) or not LATEST <= before <= LEAD:
        raise No("it is not the time to begin this slot")
    if (live / f"rounds/round-{number}.begun").exists() or (live / f"rounds/round-{number}").exists():
        raise No("this slot was begun before")
    try:
        private.hashes()
    except private.NoList as no:
        raise No(str(no)) from None
    if not now.signs(live, at):
        raise Paused("my computer does not sign the logins on the console now")
    return number


def still(slot, live, its_plan):
    """What `may` asked once, asked again: until the crash is ordered each of these can change, and the other program can write down a stop."""
    at = clock()
    if why := now.stopped(now.rounds(live, its_plan, at), live):
        raise NotBegun(f"the crashes have ended: {why}")
    if not now.signs(live, at):
        raise NotBegun("my computer does not sign the logins on the console any more")
    if at > plan.seconds(slot) + LATE:
        raise NotBegun("it is too late for the order")
    try:
        private.hashes()
    except private.NoList as no:
        raise NotBegun(str(no)) from None


def unchanged(programs):
    rows = [line.split("  ", 1) for line in FROZEN.read_text(encoding="utf-8").splitlines()]
    try:
        same = bool(rows) and all(hashlib.sha256((programs / name).read_bytes()).hexdigest() == its_sum for its_sum, name in rows)
    except OSError:
        same = False
    if not same:
        raise Unsafe("programs")


def usual_start(programs, to):
    code, _ = run([BASH, os.environ["READY"]], programs, START, to)
    if code:
        raise NotBegun(f"the server did not come back from its usual start: {code}")


def protected(programs):
    end = clock() + YES_IN
    while True:
        code, said = run([BASH, "tests/metal/server.sh", "ssh", "2", STATUS], programs, 60)
        lines = said.splitlines()
        if code == 0 and YES in lines and lines[-1] == "status 0":
            return
        if clock() > end:
            raise Unsafe("protected")
        sleep(5)


def drawn(slot, programs):
    """The processor that the public beacon says for this slot, and what order.py said of it. The beacon's round was named with the plan."""
    number = plan.beacon(slot)
    wait(plan.seconds(slot) - plan.DRAWN + 5)
    while True:
        code, said = run([sys.executable, "-B", "order.py", number], programs, 60)
        rows = said.splitlines()
        if code == 0 and len(rows) > 1 and rows[0].startswith(f"# round {number}, ") and (first := re.fullmatch(r" *1 (\d+) 0", rows[1])):
            return int(first[1]), "\n".join(rows[:2]) + "\n"
        if clock() > plan.seconds(slot) - BEGIN:
            raise NotBegun("the beacon does not answer")
        sleep(10)


# ---- The round, as pair.sh of results/rented-13 plays it, with one crash.

def settings(slot, live, programs, its_plan):
    """server.json as it was filled in for results/rented-13, with the last moments of this slot and the number of crashes of this plan."""
    last = plan.seconds(slot)
    its = json.loads((programs / "server.json").read_text(encoding="utf-8")) | dict(last_begin=last + LATE // 2, last_order=last + LATE, most_crashes=len(its_plan["slots"]))
    (live / "server.json").write_text(json.dumps(its, indent=2) + "\n", encoding="utf-8")


def left(slot):
    """The seconds that the program of the round has."""
    return plan.seconds(slot) + LATE + LONGEST - clock()


def loop(out, slot, caller, env, programs, ends=()):
    """The program that crashes the server. Its code, and what it said is in said.txt."""
    env = env | dict(ALIVE=",".join(map(str, ends)))
    return run([sys.executable, "-B", ONE, "row", out, "--server", "2", "--caller", caller, "--last", plan.seconds(slot) + LATE, "--beacon", f"{out}.beacon", "--crashes", "1"],
               programs, left(slot), Path(f"{out}.said"), GRACE, env=env, **kept(*ends))[0]


def another(live, out, code):
    """Whether there may ever be another crash after this one. When it is not known, it is no: the reason is written down, and that stops all.
    <code> is the one of the round's program, or None when it could not be started or waited for."""
    why = "broke"  # Until something says that all is well. So it also stands there when a line here breaks.
    try:
        said = Path(f"{out}.said").read_text(encoding="utf-8", errors="replace")
        if "IS STILL OPEN TO OTHERS" in said or (out / PORT).exists() or code is not None and (code < 0 or code == 124):
            why = "port"
        elif code == 3:  # The loop ends so when the console has errors of the hardware.
            why = "hardware"
        elif code in (0, 1, 2) and LAST_LINE.search(said):
            why = next((name for words, name in UNSAFE if words in said), "broke" if news.crashed(out) and not news.panicked(out) else None)
    finally:
        if why:
            now.unsafe(live, why)


def crash(out, slot, first, live, programs, its_plan):
    """Plays it, and gives the word."""
    console = Path(os.environ["AYW_STATE"]) / "metal-2/console.txt"
    if not console.is_file():
        raise NotBegun("no console is recorded")
    settings(slot, live, programs, its_plan)
    env = os.environ | dict(PROGRAMS=str(programs), SERVER_JSON=str(live / "server.json"), ORDERS=str(live / "orders.txt"), ORDER=str(first), CRASH_AT=str(plan.seconds(slot)))
    if run([sys.executable, "-B", ONE, "may-begin"], programs, 60, env=env)[0]:
        raise NotBegun("the programs say that no round begins now")
    shown, said = run([BASH, "tests/metal/server.sh", "show", "2"], programs, 60)
    caller = re.search(r"^listener_address=(\S+)$", said, re.M)
    if shown or not caller:
        raise NotBegun("the server does not say from where it is asked")
    begin, seen, beacon = console.stat().st_size, Path(f"{out}.panics"), Path(f"{out}.beacon")
    looks = subprocess.Popen([sys.executable, "-I", "tests/hundred/panics.py", str(seen), f"A={console}"], cwd=programs, stdin=subprocess.DEVNULL)
    beacon.mkdir()  # real.py wants its folder. No moment is drawn here, so nothing is asked of the beacon.
    try:
        for _ in range(100):
            if seen.exists():
                break
            time.sleep(0.1)
        else:
            raise NotBegun("the look at the console did not begin")
        still(slot, live, its_plan)
        if looks.poll() is not None:  # It makes its file first, and can end after that.
            raise NotBegun("the look at the console ended before the round")
        code = None
        with ends_of(looks) as ends:
            try:
                code = loop(out, slot, caller[1], env, programs, ends)
            finally:
                another(live, out, code)
                if looks.poll() is not None:  # Then a panic may be missing in what it wrote.
                    now.unsafe(live, "broke")
    finally:
        looks.kill()
        looks.wait()
        beacon.rmdir()
    if not out.exists():  # The loop makes it before it asks the server for anything.
        out.mkdir()
        (out / "stopped.txt").write_text("NOT BEGUN the program ended before it asked the server for anything\n", encoding="utf-8")
    seen.replace(out / "panics.txt")
    Path(f"{out}.said").replace(out / "said.txt")
    if not (out / "console-A.txt").exists():  # The loop writes it at its end, and it may not have come to that.
        with console.open("rb") as file:
            file.seek(begin)
            (out / "console-A.txt").write_bytes(file.read())
    return counted(out, code, programs)


def ends(name, panics):
    """How this counter ends: its whole last line for each of its codes, after so many panics. With another one it broke off."""
    if name == "second-count.txt":
        return {0: "HELD", 1: "LOST", 2: "NOT COUNTED: .+"}
    if name == "whole.txt":
        fewer = "|".join(map(str, range(panics))) or "(?!)"
        return {0: f"whole again after {panics} of {panics} crashes in a row", 1: f"whole again after (?:{fewer}) of {panics} crashes in a row|NOTHING SHOWN: .+"}
    return {0: r"HELD through \d+|LOST .+|NOT KNOWN .+"}


def counted(out, code, programs):
    """Each counter counts, and its words are kept with the round."""
    def count(name, *words):
        code = run([sys.executable, "-I", *words], programs, COUNTS, out / name)[0]
        said = (out / name).read_bytes().decode(errors="replace")
        last = said.splitlines()[-1:]
        if not said.endswith("\n") or not re.fullmatch(ends(name, panics).get(code, "(?!)"), "".join(last)):
            now.unsafe(out.parents[1], "broke")
            return code or -1  # A 0 without the last line that belongs to it is none.
        return code
    panics = len((out / "panics.txt").read_text(encoding="utf-8").splitlines())
    second = count("second-count.txt", "tests/hundred/count.py", out)
    its = count("whole.txt", "tests/rounds/next/whole.py", "judge", out / "looks", panics)
    third_code = count("third-count.txt", "third.py", out)
    count("third-count-repaired.txt", "third-repaired.py", out)  # Printed beside it. It decides nothing.
    third = (out / "third-count.txt").read_text(encoding="utf-8", errors="replace").splitlines()[-1:]
    load = (out / "load/word.txt").read_text(encoding="utf-8").split()[:1] if (out / "load/word.txt").exists() else []
    return word(out, code, second, its, "".join(load) or "without a word", "".join(third)[:120] or "no word", third_code)


def word(out, code, second, its, load, third, third_code):
    """word.sh of results/rented-13, for a round of one crash. The first that fits, from above. Two things are asked more strictly: a counter that said
    HELD has to end with 0, and whether anything crashed is said by all that news.crashed asks."""
    each = f"the loop {code}, the second counter {second}, the third counter {third_code}: {third}, the server {its}, the load {load}"
    ordered, seen = news.crashed(out), news.panicked(out)
    ended = (out / "stopped.txt").read_text(encoding="utf-8").splitlines()[:1] if (out / "stopped.txt").exists() else []
    said = (out / "second-count.txt").read_text(encoding="utf-8", errors="replace").splitlines()
    if (code, second, its, third_code, load, third) == (0, 0, 0, 0, "HELD", "HELD through 1"):
        return "HELD"
    if not ordered and ended and ended[0].startswith("NOT BEGUN "):
        return f"NOT BEGUN: {ended[0].removeprefix('NOT BEGUN ')}"
    if seen and (third.startswith("LOST") or load == "LOST" or any(line.startswith("LOST") for line in said)):
        return f"LOST: {each}"
    return f"NOT HELD: {each}"


def finish(out, number, slot, its_word, draw):
    """Writes the word and the entry for the page. HELD stands there only when the raw files say it too, and LOST whenever they do."""
    out.mkdir(exist_ok=True)
    its_word = news.outcome(out, its_word)
    if draw:
        (out / "draw.txt").write_text(draw, encoding="utf-8")

    def entry():
        (out / "word.txt").write_text(its_word + "\n", encoding="utf-8")
        return news.entry(out, number, slot)
    try:
        one = entry()
    except news.Refused as no:
        its_word = f"NOT HELD: the counters say HELD, but {no}" if its_word == "HELD" else its_word
        try:
            one = entry()
        except news.Refused:
            one = news.bare(its_word.split(":")[0], number, slot)
    if news.leaked(out):
        now.unsafe(out.parents[1], "private")
    new = out / "entry.json.new"
    new.write_text(json.dumps(one, indent=1) + "\n", encoding="utf-8")
    os.replace(new, out / "entry.json")
    return one["result"]


def play(slot, live, programs, its_plan):
    number = may(slot, live, its_plan)
    (live / "rounds").mkdir(exist_ok=True)
    out = live / f"rounds/round-{number}"
    try:
        with Path(f"{out}.begun").open("x", encoding="utf-8") as file:
            file.write(plan.utc(clock()) + "\n")
    except FileExistsError:
        raise No("this slot was begun before") from None
    whole = False
    try:
        its_word, draw = played(slot, out, live, programs, its_plan)
        result = finish(out, number, slot, its_word, draw)
        whole = True
    finally:  # Also when somebody ends this program in the middle.
        if not whole:
            now.unsafe(live, "broke")
    print(f"{plan.utc(clock())} slot {slot}: {result}", flush=True)
    return dict(zip(news.RESULTS, (0, 1, 1, 3)))[result]


def played(slot, out, live, programs, its_plan):
    """All of a round but its entry: its word, and what the beacon said."""
    draw, began = "", False
    try:
        unchanged(programs)
        usual_start(programs, Path(f"{out}.ready.txt"))
        protected(programs)
        first, draw = drawn(slot, programs)
        wait(plan.seconds(slot) - BEGIN)
        still(slot, live, its_plan)
        unchanged(programs)
        began = True
        return crash(out, slot, first, live, programs, its_plan), draw
    except NotBegun as no:
        return f"NOT BEGUN: {no}", draw
    except Unsafe as no:
        now.unsafe(live, str(no))
        return f"NOT BEGUN: {now.SAFETY[str(no)]}", draw
    except Exception as error:  # Whatever broke here, it was not expected. The round gets a word that is not HELD, and no other one is played.
        now.unsafe(live, "broke")
        return f"NOT {'HELD' if began else 'BEGUN'}: slot.py broke off: {type(error).__name__}", draw


def note(live, slot, no):
    with (live / "refused.jsonl").open("a", encoding="utf-8") as file:
        file.write(json.dumps(dict(at_utc=plan.utc(clock()), slot=slot, why=str(no))) + "\n")
    print(f"{plan.utc(clock())} slot {slot} is not played: {no}", flush=True)
    return no.code


def every(live, programs, its_plan):
    for slot in its_plan["slots"]:
        latest = plan.seconds(slot) - LATEST
        if clock() > latest:
            continue
        wait(plan.seconds(slot) - LEAD)
        while True:
            try:
                play(slot, live, programs, its_plan)
                break
            except Stopped as no:
                return note(live, slot, no)
            except Paused as no:  # It may come back in time.
                if clock() + 30 > latest:
                    note(live, slot, no)
                    break
                sleep(30)
            except No as no:
                note(live, slot, no)
                break
    return 0


def main(words):
    for name in ("LIVE", "PROGRAMS", "AYW_STATE", "READY", "PRIVATE_HASHES", "OWN_NAME"):
        if not os.environ.get(name):
            sys.exit(f"{name} is not set, see the top of slot.py")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))  # So that a round that runs is ended in order, and that it is written down.
    live, programs, its_plan = Path(os.environ["LIVE"]).resolve(), Path(os.environ["PROGRAMS"]).resolve(), plan.read()
    if words != ["all"] and (len(words) != 2 or words[0] != "play"):
        sys.exit(__doc__)
    try:
        with alone(live):
            return every(live, programs, its_plan) if words == ["all"] else play(words[1], live, programs, its_plan)
    except No as no:
        return note(live, words[-1], no)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
