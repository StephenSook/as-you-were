#!/usr/bin/env python3
"""The two halves of plain.sh that look at the machine from outside.

plain.py ask <host> <port> <seconds> <file> <value> [--again]
    one TCP connection, one question every 50 ms, every line kept with this computer's own clock. With --again it does not
    hand the value over, and tries until a connection is answered. Exit code 1 if there was no answer at all.
plain.py wait <file> <value> <seconds> [<answers>]
    until so many right answers are in that file (1). Exit code 1 if they do not come.
plain.py check <folder>...
    says what the raw files of each round show, and counts them. It reads nothing else and believes no summary.
"""
import hashlib
import json
import pathlib
import re
import socket
import sys
import time


def now():
    return time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)


def right(answer, value):
    return answer["proof"] == hashlib.sha256(f"{value} {answer['q']}".encode()).hexdigest()


def ask(host, port, seconds, path, value, again):
    """True if there was an answer."""
    end, answered = now() + int(seconds * 1e9), False
    with open(path, "w", buffering=1) as out:

        def put(**what):
            out.write(json.dumps({"ns": now(), **what}) + "\n")

        q = 0
        while True:
            try:
                with socket.create_connection((host, port), 1) as s, s.makefile("rw") as f:
                    s.settimeout(1 if again else seconds)
                    while now() < end:
                        q += 1
                        question = {"q": q}
                        if q == 1 and not again:
                            question["keep"] = value
                        put(asked=question)
                        f.write(json.dumps(question) + "\n")
                        f.flush()
                        answer = f.readline()
                        if not answer:
                            raise ConnectionError("closed by the other side")
                        put(answer=json.loads(answer))
                        answered = True
                        if again:
                            put(end="answered")
                            return True
                        time.sleep(0.05)
                put(end="time is over")
                return answered
            except OSError as error:
                put(end=f"{type(error).__name__}: {error.strerror or error}")
                if not again or now() > end:
                    return answered
                time.sleep(0.2)


def wait(path, value, seconds, answers=1):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        said = []
        if pathlib.Path(path).exists():
            with open(path) as file:
                said = [json.loads(line) for line in file if line.endswith("\n")]
        if sum("answer" in x and right(x["answer"], value) for x in said) >= answers:
            return True
        time.sleep(0.1)
    return False


# The panic is on the console before the other processors stop: for a moment the server still answers, also a new connection.
# It starts again two seconds after the panic. Only from here on does an answer say that something lived on.
SETTLED = 2e9

BOOT = "[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}"


# What a round consists of. One that broke off has only the last three.
FILES = ("start.jsonl", "caller.jsonl", "after.jsonl", "console-1.txt", "faults.txt", "meta.json")


def lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def judge(folder, seen):
    """One round: its exit code, the word that it is counted by, what there is to say about it, and what it showed."""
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
    if "broke_off" in meta:
        why = meta["broke_off"]
        return incomplete("the round broke off" + (f": {why}" if isinstance(why, str) else ""))
    # Drawn anew for each round, so it is the round's name, whatever its folder is called.
    kept = meta["value"]
    if kept in seen:
        return incomplete(f"this is the same round as {seen[kept]}")
    seen[kept] = folder.name

    start, old, new = (lines(folder / name) for name in FILES[:3])
    missing, crash, planted = [], meta["crash_ns"], meta["planted"]
    before = [x["answer"] for x in old if "answer" in x and x["ns"] < crash]
    late = [x["answer"] for x in old if "answer" in x and x["ns"] >= crash]
    asked = sum("asked" in x for x in new)
    if len(before) < 20:
        return incomplete(f"only {len(before)} answers before the crash")

    # The first caller of all found a machine without a value. From then on one machine answers, each question once and in turn.
    opened = [x["answer"] for x in start if "answer" in x]
    if len(opened) != 1 or opened[0]["proof"] is not None:
        return incomplete("start.jsonl does not show a new machine without a value")
    born = opened[0]["boot"]
    if not all(re.fullmatch(BOOT, str(x)) for x in (born, meta["server_boot_before"], meta["server_boot_after"])):
        return incomplete("a boot id is none")
    if not all(right(answer, kept) for answer in before + late):
        missing.append("a wrong answer on the open connection")
    if any(answer["boot"] != born for answer in before + late):
        missing.append("not one machine on the open connection")
    talk = [x for x in old if "end" not in x]
    if any((x.get("asked") or x.get("answer", {})).get("q") != i // 2 + 1 or ("asked" in x) == i % 2 for i, x in enumerate(talk)):
        missing.append("questions and answers on the open connection are not in turn")
    counts = [opened[0]["count"]] + [answer["count"] for answer in before + late]
    steps = [b - a for a, b in zip(counts, counts[1:])]
    # The new caller of a calm round asks the same machine in between.
    if min(steps) < 1 or sum(steps) - len(steps) > asked or set(steps[:len(before)]) != {1}:
        missing.append("the machine did not count each question once")
    if not any(crash - 5e8 < x["ns"] < crash for x in old if "answer" in x):
        missing.append("no answer in the last half second before the crash")

    end = old[-1].get("end")
    alive = any(x["ns"] > crash + SETTLED for x in old if "answer" in x)
    connection = "kept" if end == "time is over" and alive else "reset" if "reset" in str(end).lower() else ""
    if end is None or sum("end" in x for x in old) != 1 or old[-1]["ns"] < crash:
        missing.append("nothing says how the connection ended")
    elif not connection:
        missing.append(f"the connection ended with {end}, and not with a reset")
    console = (folder / "console-1.txt").read_text(errors="replace")
    panics, ours = (console.count(f"Kernel panic - not syncing{x}") for x in ("", ": sysrq triggered crash"))
    if planted not in (0, 1) or not panics == ours == planted:
        missing.append(f"{panics} panics on the console, {ours} of them by sysrq, {planted} planted")

    boot, value = "", ""
    first = next((i for i, x in enumerate(new) if "answer" in x), None)
    if first is None:
        missing.append("no new connection was answered")
    else:
        if new[first]["ns"] < crash + SETTLED:
            missing.append("the new connection was answered before the server was down")
        answer = new[first]["answer"]
        boot = "same" if answer["boot"] == born else "different"
        # Gone is what the machine says itself: it has no value, and it counts from the start, so not more than was asked.
        if not re.fullmatch(BOOT, str(answer["boot"])):
            missing.append("a boot id is none")
        elif right(answer, kept) and answer["count"] > before[-1]["count"]:
            value = "kept"
        elif answer["proof"] is None and 1 <= answer["count"] <= asked and boot == "different":
            value = "gone"
        else:
            missing.append(f"what the machine says afterwards does not fit together: proof {str(answer['proof'])[:12]}, count "
                           f"{answer['count']} after {asked} questions, boot id {boot}")
    if missing:
        return incomplete("; ".join(missing))

    server = "same" if meta["server_boot_before"] == meta["server_boot_after"] else "different"
    moment = "the crash was asked for" if planted else "the moment at which nothing was planted"
    seconds = (new[first]["ns"] - crash) / 1e9
    shown = {"planted": planted, "connection": connection, "boot": boot, "value": value, "seconds": seconds}
    said = (f"{'CONTROL' if planted else 'CALM'} plain virtax: connection {connection}, boot id {boot}, value {value}\n"
            f"  {folder.name}: {len(before)} answers before and {len(late)} after {moment}; server's boot id {server}; "
            f"a new connection answered {seconds:.1f} s after it; the machine counts from "
            f"{new[first]['answer']['count']} (it was at {(before + late)[-1]['count']})")
    if planted:
        lost = (connection, boot, value, server) == ("reset", "different", "gone", "different")
        return (0, "lost everything", said, shown) if lost else (1, "did not", said, shown)
    kept_all = (connection, boot, value, server) == ("kept", "same", "kept", "same")
    return (0, "calm and kept everything", said, shown) if kept_all else (1, "calm and did not", said, shown)


def check(folders):
    counted = dict.fromkeys(("lost everything", "did not", "calm and kept everything", "calm and did not", "incomplete", "invalid"), 0)
    seen, worst = {}, 0
    for folder in folders:
        folder = pathlib.Path(folder).resolve()
        try:
            code, word, said, _ = judge(folder, seen)
        except (OSError, ValueError, KeyError, TypeError, IndexError) as error:
            code, word, said = 2, "incomplete", f"INCOMPLETE {folder.name}: it cannot be read: {type(error).__name__}: {error}"
        print(said)
        counted[word] += 1
        worst = max(worst, code)
    # Rounds without a crash are named only when there are any.
    print(f"{len(folders)} rounds: " + ", ".join(f"{n} {word}" for word, n in counted.items() if n or "calm" not in word))
    return worst


if __name__ == "__main__":
    if len(sys.argv) >= 7 and sys.argv[1] == "ask":
        sys.exit(not ask(sys.argv[2], int(sys.argv[3]), float(sys.argv[4]), sys.argv[5], sys.argv[6], "--again" in sys.argv[7:]))
    elif len(sys.argv) in (5, 6) and sys.argv[1] == "wait":
        sys.exit(not wait(sys.argv[2], sys.argv[3], float(sys.argv[4]), *map(int, sys.argv[5:])))
    elif len(sys.argv) >= 3 and sys.argv[1] == "check":
        sys.exit(check(sys.argv[2:]))
    else:
        sys.exit(__doc__)
