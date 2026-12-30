#!/usr/bin/env python3
"""The two halves of plain.sh that look at the machine from outside.

plain.py ask <host> <port> <seconds> <file> <value> [--again]
    one TCP connection, one question every 50 ms, every line kept with this computer's own clock. With --again it does not
    hand the value over, and tries until a connection is answered. SIGTERM ends it before its time, and it says how it stood
    then. Exit code 1 if there was no answer at all.
plain.py wait <file> <value> <seconds> [<answers> [<ns>]]
    until so many right answers are in that file (1), all later than that time of this computer's clock. Exit code 1 if they do
    not come, or if the last question waits for longer than SILENCE.
plain.py check <folder>...
    says what the raw files of each round show, and counts them. It reads nothing else and believes no summary.
"""
import hashlib
import json
import pathlib
import re
import signal
import socket
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
import deaf  # noqa: E402


def now():
    return time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)


def right(answer, value):
    return answer["proof"] == hashlib.sha256(f"{value} {answer['q']}".encode()).hexdigest()


def unconfirmed(connection):
    """How many bytes that were sent the other side has not confirmed. Only these does Linux ever send again."""
    import fcntl  # not there on every computer on which a round is looked at
    import termios
    return int.from_bytes(fcntl.ioctl(connection, termios.TIOCOUTQ, bytes(4)), sys.byteorder)


def ask(host, port, seconds, path, value, again):
    """True if there was an answer."""
    began, answered, waits, open_yet, opens = now(), False, None, {}, not again
    end = began + int(seconds * 1e9)

    def silent(*_):
        if waits or opens:
            raise TimeoutError(SILENT)

    def enough(*_):
        nonlocal end
        end = now()
        # A question that was asked just now still has the rest of its second, or a whole one if it is only about to be asked.
        # The other side may be gone by then, and without this the caller would wait as long as it was told at its start.
        signal.setitimer(signal.ITIMER_REAL, max(0.001, 1 - (end - (waits or end)) / 1e9))

    signal.signal(signal.SIGALRM, silent)
    signal.signal(signal.SIGTERM, enough)
    with open(path, "w", buffering=1) as out:

        def put(**what):
            out.write(json.dumps({"ns": now(), **what}) + "\n")

        q = 0
        while True:
            # One try takes a second, or a tenth of the time that was waited so far. So an answer that needs longer comes
            # through too, and no time that is counted from here is wrong by more than that tenth.
            patience = max(1, (now() - began) / 1e10)
            try:
                # Who stays on one connection has this one try, and on a slow computer it can take longer than a second. How
                # long is not what is measured here, only the answers are.
                with socket.create_connection((host, port), patience if again else 60) as s, s.makefile("rw") as f:
                    s.settimeout(patience if again else seconds)
                    opens = False
                    while now() < end:
                        q += 1
                        question = {"q": q}
                        if q == 1 and not again:
                            question["keep"] = value
                        put(asked=question)
                        waits = now()
                        f.write(json.dumps(question) + "\n")
                        f.flush()
                        try:
                            answer = f.readline()
                        except TimeoutError:
                            open_yet = {"unconfirmed": unconfirmed(s)}
                            raise
                        if not answer:
                            raise ConnectionError("closed by the other side")
                        put(answer=json.loads(answer))
                        answered, waits = True, None
                        if again:
                            put(end="answered")
                            return True
                        time.sleep(0.05)
                put(end="time is over")
                return answered
            except OSError as error:
                put(end=f"{type(error).__name__}: {error.strerror or error}", **({} if again else open_yet))
                if not again or now() > end:
                    return answered
                time.sleep(0.2)


def wait(path, value, seconds, answers=1, since=0):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        said = []
        if pathlib.Path(path).exists():
            with open(path) as file:
                said = [json.loads(line) for line in file if line.endswith("\n")]
        if sum("answer" in x and x["ns"] > since and right(x["answer"], value) for x in said) >= answers:
            return True
        if said and "asked" in said[-1] and now() - said[-1]["ns"] > SILENCE:
            return False
        time.sleep(0.1)
    return False


# The panic is on the console before the other processors stop: for a moment the server still answers, also a new connection.
# It starts again two seconds after the panic. Only from here on does an answer say that something lived on.
SETTLED = 2e9
# So long the old connection has to be without an answer to an open question, after a new one was answered, or its silence
# counts for nothing. Linux sends a question that was not confirmed again after 120 s at the latest (TCP_RTO_MAX), and the
# new Linux answers it with a reset. One that was confirmed before the crash is never sent again: that caller waits for good.
SILENCE = 120e9
SILENT = "no answer"

BOOT = "[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}"


# What a round consists of. One that broke off has only the last three.
FILES = ("start.jsonl", "caller.jsonl", "after.jsonl", "console-1.txt", "faults.txt", "meta.json")


def lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def unlike(said, value=None):
    """What is wrong with the file of one caller; nothing if it is what ask() writes from its first line to its last. Without
    a value it is the caller who tries until one connection is answered, with one the caller who stays on a connection."""
    times, number, waits, answered = [x.get("ns") for x in said], 0, False, False
    if not all(isinstance(x, int) for x in times) or times != sorted(times):
        return "its times are none, or go back"
    for place, x in enumerate(said, 1):
        what, last = [key for key in x if key != "ns"], place == len(said)
        fits = False
        if what == ["asked"] and not waits and (value or not answered):
            number, waits = number + 1, True
            fits = not last and x["asked"] == {"q": number, **({"keep": value} if value and number == 1 else {})}
        elif what == ["answer"] and waits:
            waits, answered = False, True
            fits = not last and x["answer"]["q"] == number
        elif value and (what == ["end"] or what == ["end", "unconfirmed"] and type(x["unconfirmed"]) is int):
            fits = last
        elif what == ["end"]:
            waits, fits = False, last == answered == (x["end"] == "answered")
        if not fits:
            return f"line {place} of {len(said)} is not what has to come there: {json.dumps(x)[:80]}"
    return "" if said and what[0] == "end" else "nothing is in it"


def armed(ours):
    """Who made the second Linux ready. Before this was written down, it was always a unit that the test had brought."""
    unit = ours.get("armed_by", "/etc/systemd/system/raise-arm.service")
    words = {"/run/systemd/generator/raise-arm.service": "armed by what its installer put there", "/etc/systemd/system/raise-arm.service": "armed by a unit of the test"}
    return words.get(unit)


# Machines that answered after the crash as they had to, and what became of them within the next minute.
HALVES = {"HALF DEAF": "half deaf", "SILENT": "silent later", "WAS SILENT": "silent for a while later", "STARTED ANEW": "started anew later"}
# One that answered, and then did not for SILENCE, although nothing had been planted yet.
UNPLANTED = "silent without a planted crash"


def judge(folder, seen):
    """One round: its exit code, the word that it is counted by, what there is to say about it, and what it showed. One connection
    that goes on says nothing about the machine's other processors, so they are looked at by themselves: this can only make a round
    worse. Rounds from before they were asked are what they were."""
    code, word, said, shown = answered(folder, seen)
    if code > 1:
        return code, word, said, shown
    meta = json.loads((folder / "meta.json").read_text())
    if "looks" not in meta:
        return code, word, said, shown
    if meta["looks"] not in {line.split("  ", 1)[1] for line in (folder / "SHA256SUMS").read_text().splitlines()}:
        whole, what = "INCOMPLETE", f"SHA256SUMS does not have {meta['looks']}"
    else:
        whole, what = deaf.check(folder / meta["looks"], meta["crash_ns"], anew=meta["planted"] == 1 and "ours" not in meta, calm=not meta["planted"], timed=True)
    if whole != "INCOMPLETE":
        shown["whole"] = whole
    elif not code:
        return 2, "incomplete", f"INCOMPLETE {folder.name}: {what}", None
    if deaf.WORDS[whole] == 1 and not code:
        first, rest = said.split("\n", 1)
        return 1, HALVES[whole], f"{whole}: {what}\n  {re.sub('^(CARRIED ON|CONTROL|CALM) ', '', first)}\n{rest}", shown
    return code, word, f"{said}\n  {what}", shown


def answered(folder, seen):
    """The same, from the two connections alone."""
    def incomplete(why):
        return 2, "incomplete", f"INCOMPLETE {folder.name}: {why}", None

    sums = dict(reversed(line.split("  ", 1)) for line in (folder / "SHA256SUMS").read_text().splitlines())
    changed = [name for name, sum in sums.items() if hashlib.sha256((folder / name).read_bytes()).hexdigest() != sum]
    if changed:
        return incomplete(f"changed since the round: {', '.join(changed)}")
    meta = json.loads((folder / "meta.json").read_text())
    absent = [name for name in (FILES[3:] if "broke_off" in meta else FILES) if name not in sums]
    if absent:
        return incomplete(f"SHA256SUMS does not have {', '.join(absent)}")
    faults = (folder / "faults.txt").read_text(errors="replace").splitlines()
    if faults:
        return 3, "invalid", (f"INVALID {folder.name}: the server died of shadow stack faults, {len(faults)} lines in faults.txt: "
                              f"{faults[0][:120]}"), None
    ours = meta.get("ours")
    if ours and not all(re.fullmatch(x, str(ours[name])) for name, x in (("commit", "[0-9a-f]{40}"), ("manifest_sha256", "[0-9a-f]{64}"))):
        return incomplete("meta.json does not say what our build was made from")
    if ours and not armed(ours):
        return incomplete(f"the second Linux was made ready by a unit that is not known here: {ours['armed_by']}")
    if ours and "unanswered" in meta:
        # The crash is there, and nothing came after it. That is no round that broke off, it is the worst that can come out.
        old, new = lines(folder / "caller.jsonl"), lines(folder / "after.jsonl")
        before, late = (sum("answer" in x and (x["ns"] > meta["crash_ns"]) == after for x in old) for after in (False, True))
        waited = (new[-1]["ns"] - meta["crash_ns"]) / 1e9
        if before >= 20 and waited >= meta["unanswered"] and not any("answer" in x for x in new) and "sysrq triggered crash" in (folder / "console-1.txt").read_text():
            shown = {"ours": ours, "planted": 1, "connection": "silent", "boot": "none", "value": "gone", "seconds": None, "virtax": None}
            return 1, "did not carry on", (f"LOST As You Were: no new connection was answered for {waited:.0f} s after the crash\n"
                                           f"  {folder.name}: over the open connection the machine answered {before} questions before the crash was ordered and {late} after it; our build of "
                                           f"commit {ours['commit'][:12]}, {armed(ours)}"), shown
    if "broke_off" in meta:
        why = "the round broke off" + (f": {meta['broke_off']}" if isinstance(meta["broke_off"], str) else "")
        return uncrashed(folder, meta, sums, incomplete, why) if "no_crash" in meta else incomplete(why)
    # Drawn anew for each round, so it is the round's name, whatever its folder is called.
    kept = meta["value"]
    if kept in seen:
        return incomplete(f"this is the same round as {seen[kept]}")
    seen[kept] = folder.name

    start, old, new = (lines(folder / name) for name in FILES[:3])
    missing, crash, planted = [], meta["crash_ns"], meta["planted"]
    # What does not fit is a gap in the record. With our build that goes only for the time before the crash: whatever is wrong
    # after it is what must not happen, so it is a loss and is counted as one.
    broken = [] if ours else missing
    release = version(meta)
    if not release:
        return incomplete(f"it was not {'our build' if ours else 'virtax as its makers publish it'}: {meta['virtax']}")
    if not re.fullmatch("[0-9a-f]{32}", str(kept)):
        return incomplete("meta.json names no value that the machine was given")
    for name, said, value in (("start.jsonl", start, None), ("caller.jsonl", old, kept), ("after.jsonl", new, None)):
        wrong = unlike(said, value)
        if wrong:
            return incomplete(f"{name}: {wrong}")
    if not start[-1]["ns"] <= old[0]["ns"] < crash <= min(old[-1]["ns"], new[0]["ns"]):
        return incomplete("the three callers and the crash did not come one after the other")
    before = [x["answer"] for x in old if "answer" in x and x["ns"] < crash]
    late = [x["answer"] for x in old if "answer" in x and x["ns"] >= crash]
    asked = sum("asked" in x for x in new)
    if len(before) < 20:
        return incomplete(f"only {len(before)} answers before the crash")

    # The first caller of all found a machine without a value. From then on one machine answers, each question once and in turn.
    opened = start[-2]["answer"]
    if opened["proof"] is not None or not 1 <= opened["count"] <= sum("asked" in x for x in start):
        return incomplete("start.jsonl does not show a new machine without a value")
    born = opened["boot"]
    linuxes = [meta[name] for name in ("server_boot_before", "server_boot_after", *(["second_boot"] if ours else []))]
    if not all(re.fullmatch(BOOT, str(x)) for x in (born, *linuxes)):
        return incomplete("a boot id is none")
    for answers, wrong in ((before, missing), (late, broken)):
        if not all(right(answer, kept) for answer in answers):
            wrong.append("a wrong answer on the open connection")
        if any(answer["boot"] != born for answer in answers):
            wrong.append("not one machine on the open connection")
    counts = [opened["count"]] + [answer["count"] for answer in before + late]
    steps = [b - a for a, b in zip(counts, counts[1:])]
    # The new caller of a calm round asks the same machine in between.
    if set(steps[:len(before)]) != {1}:
        missing.append("the machine did not count each question once")
    elif min(steps) < 1 or sum(steps) - len(steps) > asked:
        broken.append("the machine did not count each question once")
    # Up to the crash the connection was as before: silent for no longer than between two answers of the time before. A slow
    # computer can have a longer silence just then, and the machine was alive all the same when it answers after the order and
    # before the panic is on the console. A later answer can come from after the crash, so it says nothing about this moment.
    when = [x["ns"] for x in old if "answer" in x and x["ns"] < crash]
    panic_after = meta.get("panic_after_ns", crash)
    if planted and not ours and not crash <= panic_after <= new[0]["ns"]:
        return incomplete("panic_after_ns must fall between the crash order and the new caller")
    alive_yet = any("answer" in x and crash <= x["ns"] < panic_after for x in old)
    if not alive_yet and crash - when[-1] > max(5e8, *(b - a for a, b in zip(when, when[1:]))):
        missing.append("no answer shortly before the crash")

    end = old[-1]["end"]
    # Plain Linux waits two seconds from the panic to restart. The SSH order can take longer than that
    # to arrive. Use the last console check without a panic, or the order for older recordings.
    settled = (panic_after if planted and not ours else crash) + SETTLED
    alive = any(x["ns"] > settled for x in old if "answer" in x)
    waited = (old[-1]["ns"] - max(old[-2]["ns"], new[-2]["ns"])) / 1e9
    if end == "time is over" and alive:
        connection = "kept"
    elif "reset" in str(end).lower():
        connection = "reset"
    elif end in (f"TimeoutError: {SILENT}", "TimeoutError: timed out") and "asked" in old[-2] and not alive and waited >= SILENCE / 1e9:
        connection = "silent"
    else:
        connection = "broken off"
        broken.append(f"the connection ended with {end}, which is no reset, and " + (
            "it had still answered after the crash" if alive else
            f"it was without an answer to an open question for {waited if 'asked' in old[-2] else 0:.0f} s after a new one was answered, not {SILENCE / 1e9:.0f}"))
    if ours and connection == "kept":
        # Not by the time alone: the server was asked which Linux it runs, and then the old connection went on being answered.
        through = sum(x["ns"] > meta["second_boot_seen_ns"] for x in old if "answer" in x)
        if through < 20 or meta["second_boot"] == meta["server_boot_before"]:
            missing.append(f"only {through} answers on the old connection after another Linux was seen on the server")
    console = (folder / "console-1.txt").read_text(errors="replace")
    panics, by_sysrq = (console.count(f"Kernel panic - not syncing{x}") for x in ("", ": sysrq triggered crash"))
    if planted not in (0, 1) or not panics == by_sysrq == planted:
        wrong = broken if by_sysrq == planted else missing  # one that was not planted came after the one that was
        wrong.append(f"{panics} panics on the console, {by_sysrq} of them by sysrq, {planted} planted")
    if ours and meta["second_boot"] != meta["server_boot_after"]:
        broken.append("the server started once more after that")

    value, last = "wrong", new[-2]
    if last["ns"] < settled:
        missing.append("the new connection was answered before the server was down")
    answer = last["answer"]
    boot = "same" if answer["boot"] == born else "different"
    # Gone is what the machine says itself: it has no value, and it counts from the start, so not more than was asked.
    if not re.fullmatch(BOOT, str(answer["boot"])):
        missing.append("a boot id is none")
    elif right(answer, kept) and answer["count"] > before[-1]["count"]:
        value = "kept"
    elif answer["proof"] is None and 1 <= answer["count"] <= asked and boot == "different":
        value = "gone"
    else:
        broken.append(f"what the machine says afterwards does not fit together: proof {str(answer['proof'])[:12]}, count "
                       f"{answer['count']} after {asked} questions, boot id {boot}")
    if missing:
        return incomplete("; ".join(missing))

    server = "same" if meta["server_boot_before"] == meta["server_boot_after"] else "different"
    moment, then = ("the crash was ordered", "the order") if planted else ("the moment at which nothing was planted", "it")
    asked_and_answered = f"over the open connection the machine answered {len(before)} questions before {moment} and {len(late)} after it"
    seconds = (last["ns"] - crash) / 1e9
    shown = {"ours": ours, "planted": planted, "connection": connection, "boot": boot, "value": value, "seconds": seconds, "virtax": release}
    silence = ""
    if connection == "silent":
        shown["silent_seconds"] = waited
        silence = f"; the old connection got no answer for {waited:.0f} s after the new Linux had answered a new connection"
        if old[-1].get("unconfirmed") == 0:
            silence += ". Its last question had arrived before the crash, so it is not sent again, and the caller learns nothing"
    # A server with virtax alone cannot be back within SETTLED, so these came from the Linux that was crashing.
    stopping = " until the server's Linux had stopped" if planted and late and not alive else ""
    said = (f"{'CONTROL' if planted else 'CALM'} plain virtax v{release}: connection {connection}, boot id {boot}, value {value}\n"
            f"  {folder.name}: {asked_and_answered}{stopping}; "
            f"the server {'has started anew' if server == 'different' else 'runs the same Linux as before'}; a new connection was answered {seconds:.1f} s after {then}, "
            + (f"and there the machine counts from {answer['count']} (it had been at {(before + late)[-1]['count']})" if boot == "different" else
               f"and there the machine counted {answer['count']}") + silence)
    if ours:
        # Linux does not die at once: for a moment it still answers. What it said then has to count like all the rest.
        times = [x["ns"] for x in old if "answer" in x and x["ns"] >= crash]
        pause = max((b - a for a, b in zip([crash, *times], times)), default=0)
        shown["pause"] = pause / 1e9
        carried = (connection, boot, value, server) == ("kept", "same", "kept", "different") and planted == 1 and not broken
        said = (f"{'CARRIED ON' if carried else 'LOST'} As You Were on virtax v{release}: connection {connection}, boot id {boot}, value {value}\n"
                f"  {folder.name}: {asked_and_answered}{f', with a longest silence of {pause / 1e9:.1f} s' if connection == 'kept' else ''}; {'; '.join(broken) or 'it counted each question once'}; "
                f"the server runs {'another Linux now' if server == 'different' else 'the same Linux as before'}; "
                f"a new connection was answered {seconds:.1f} s after {then}; our build of commit {ours['commit'][:12]}, {armed(ours)}{silence}")
        return (0, "carried on", said, shown) if carried else (1, "did not carry on", said, shown)
    if planted:
        lost = connection in ("reset", "silent") and (boot, value, server) == ("different", "gone", "different")
        return (0, "lost everything", said, shown) if lost else (1, "did not", said, shown)
    kept_all = (connection, boot, value, server) == ("kept", "same", "kept", "same")
    return (0, "calm and kept everything", said, shown) if kept_all else (1, "calm and did not", said, shown)


def version(meta):
    """The release of virtax that ran, or None when that was not what the round is about."""
    ours = f"+ayw.{meta['ours']['commit'][:12]}" if meta.get("ours") else ""
    found = re.fullmatch(rf"vx (\d+\.\d+\.\d+){re.escape(ours)}, built from [0-9a-f]{{40}}\.", str(meta["virtax"]))
    return found and found[1]


def uncrashed(folder, meta, sums, incomplete, why):
    """A round that ended before the order to crash. Its machine had answered, so a silence of SILENCE is a fault, with virtax alone
    as with our build. Every other end leaves open what it was, and says what was there."""
    if "caller.jsonl" not in sums:
        return incomplete(f"{why}. SHA256SUMS does not have caller.jsonl")
    old, kept, ours = lines(folder / "caller.jsonl"), meta["value"], meta.get("ours")
    wrong, release = unlike(old, kept), version(meta)
    if wrong or not release:
        return incomplete(f"{why}. " + (f"caller.jsonl: {wrong}" if wrong else f"It is not known which virtax ran: {meta['virtax']}"))

    def came(said):
        bad = sum(not right(x["answer"], kept) for x in said if "answer" in x)
        return f"{sum('answer' in x for x in said)} answers came" + (f", {bad} of them wrong" if bad else "")

    # The longest time from a question to its answer, or to the end.
    silent, after = max((((b["ns"] - a["ns"]) / 1e9, b) for a, b in zip(old, old[1:]) if "asked" in a), key=lambda x: x[0], default=(0, old[-1]))
    end = old[-1]["end"]
    if silent < SILENCE / 1e9 or "answer" not in after and not end.startswith("TimeoutError"):
        last = f"the last question had none for {(old[-1]['ns'] - old[-2]['ns']) / 1e9:.0f} s, and " if len(old) > 1 and "asked" in old[-2] else ""
        return incomplete(f"{why}. {came(old)}, {last}the connection ended with {end}; no crash was ordered")
    more = ". The last question had arrived" if old[-1].get("unconfirmed") == 0 else ""
    panics = (folder / "console-1.txt").read_text(errors="replace").count("Kernel panic - not syncing")
    anew = lines(folder / "lost-2-caller.jsonl")[-1:] if "lost-2-caller.jsonl" in sums else []
    if anew:
        more += "; " + ("a new connection was answered" if anew[0].get("end") == "answered" else "no new connection was answered either")
    first = "SILENT AFTER A PANIC THAT WAS NOT PLANTED" if panics else "SILENT WITHOUT A CRASH"
    said = (f"{first} {'As You Were on' if ours else 'plain'} virtax v{release}: {came(old[:old.index(after)])}, and then none for {silent:.0f} s"
            f"{', until it went on' if 'answer' in after else ''}; no crash was ordered\n"
            f"  {folder.name}: {why.removeprefix('the round broke off: ')}{more}"
            + (f"; {panics} panics on the console" if panics else "") + (f"; our build of commit {ours['commit'][:12]}, {armed(ours)}" if ours else ""))
    return 1, UNPLANTED, said, {"ours": ours, "planted": 0, "connection": "silent", "boot": "none", "value": "not asked", "seconds": None, "virtax": release}


def check(folders):
    words = {"alone": ("lost everything", "did not", "calm and kept everything", "calm and did not", *HALVES.values(), UNPLANTED),
             "ours": ("carried on", "did not carry on", *HALVES.values(), UNPLANTED)}
    nothing = ("incomplete", "invalid")
    counted, seen, worst = {None: dict.fromkeys(nothing, 0)}, {}, 0
    for folder in folders:
        folder = pathlib.Path(folder).resolve()
        try:
            code, word, said, shown = judge(folder, seen)
        except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
            code, word, shown = 2, "incomplete", None
            said = f"INCOMPLETE {folder.name}: it cannot be read: {type(error).__name__}: {error}"
        print(said)
        kind = shown and (("ours", f"{shown['ours']['commit'][:12]}, {armed(shown['ours'])}") if shown["ours"] else ("alone", shown["virtax"]))
        counted.setdefault(kind, dict.fromkeys(words[kind[0]] if kind else nothing, 0))[word] += 1
        worst = max(worst, code)
    # Rounds of two releases of virtax, of two builds of ours, or armed in two ways, are never one number. Those without a crash, those of
    # HALVES, those of UNPLANTED and those without a result are named only when there are any.
    for kind, found in sorted(counted.items(), key=lambda x: (x[0] is None, x[0] or ())):
        if not kind and not any(found.values()):
            continue
        name = ("have no result, and the line of each says why" if not kind else
                f"with virtax v{kind[1]}" if kind[0] == "alone" else f"with our build of commit {kind[1]}")
        print(f"{sum(found.values())} rounds {name}: "
              + ", ".join(f"{n} {word}" for word, n in found.items() if n or "calm" not in word and word not in (*HALVES.values(), UNPLANTED)))
    return worst


if __name__ == "__main__":
    if len(sys.argv) >= 7 and sys.argv[1] == "ask":
        sys.exit(not ask(sys.argv[2], int(sys.argv[3]), float(sys.argv[4]), sys.argv[5], sys.argv[6], "--again" in sys.argv[7:]))
    elif len(sys.argv) in (5, 6, 7) and sys.argv[1] == "wait":
        sys.exit(not wait(sys.argv[2], sys.argv[3], float(sys.argv[4]), *map(int, sys.argv[5:])))
    elif len(sys.argv) >= 3 and sys.argv[1] == "check":
        sys.exit(check(sys.argv[2:]))
    else:
        sys.exit(__doc__)
