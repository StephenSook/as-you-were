#!/usr/bin/env python3
"""The two halves of plain.sh that look at the machine from outside.

plain.py ask <host> <port> <seconds> <file> <value> [--again]
    one TCP connection, one question every 50 ms, every line kept with this computer's own clock. With --again it does not
    hand the value over, and tries until a connection is answered.
plain.py check <folder>
    says what the raw files of one round show. It reads nothing else and believes no summary.
"""
import hashlib
import json
import pathlib
import socket
import sys
import time


def now():
    return time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)


def ask(host, port, seconds, path, value, again):
    end = now() + int(seconds * 1e9)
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
                        if again:
                            put(end="answered")
                            return
                        time.sleep(0.05)
                put(end="time is over")
                return
            except OSError as error:
                put(end=f"{type(error).__name__}: {error.strerror or error}")
                if not again or now() > end:
                    return
                time.sleep(0.2)


# The panic is on the console before the other processors stop: for a moment the server still answers, also a new connection.
# It starts again two seconds after the panic. Only from here on does an answer say that something lived on.
SETTLED = 2e9


def lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def check(folder):
    folder = pathlib.Path(folder)
    meta = json.loads((folder / "meta.json").read_text())
    faults = (folder / "faults.txt").read_text(errors="replace").splitlines()
    if faults:
        print(f"INVALID {folder.name}: the server died of shadow stack faults, {len(faults)} lines in faults.txt: {faults[0][:120]}")
        return 3
    if "broke_off" in meta:
        why = meta["broke_off"]
        print(f"INCOMPLETE {folder.name}: the round broke off" + (f": {why}" if isinstance(why, str) else ""))
        return 2
    old, new = lines(folder / "caller.jsonl"), lines(folder / "after.jsonl")
    missing = []

    def right(answer):
        return answer["proof"] == hashlib.sha256(f"{meta['value']} {answer['q']}".encode()).hexdigest()

    crash = meta["crash_ns"]
    before = [x["answer"] for x in old if "answer" in x and x["ns"] < crash]
    late = [x["answer"] for x in old if "answer" in x and x["ns"] >= crash]
    after = [x for x in new if "answer" in x]
    if len(before) < 20:
        missing.append(f"only {len(before)} answers before the crash")
    if not all(right(answer) for answer in before):
        missing.append("a wrong answer before the crash")
    if not after:
        missing.append("no new connection was answered")
    elif after[0]["ns"] < crash + SETTLED:
        missing.append("the new connection was answered before the server was down")
    if not any(crash - 5e8 < x["ns"] < crash for x in old if "answer" in x):
        missing.append("no answer in the last half second before the crash")
    ended = [x["end"] for x in old if "end" in x and x["ns"] >= crash]
    if not ended:
        missing.append("nothing says how the connection ended")
    alive = any(x["ns"] > crash + SETTLED for x in old if "answer" in x)
    if ended and not alive and "reset" not in ended[-1].lower():
        missing.append(f"the connection ended with {ended[-1]}, and not with a reset")
    console = (folder / "console-1.txt").read_text(errors="replace")
    panics, ours = (console.count(f"Kernel panic - not syncing{x}") for x in ("", ": sysrq triggered crash"))
    if not panics == ours == meta["planted"]:
        missing.append(f"{panics} panics on the console, {ours} of them by sysrq, {meta['planted']} planted")
    if missing:
        print(f"INCOMPLETE {folder.name}: {'; '.join(missing)}")
        return 2

    connection = "kept" if alive else "reset"
    boot = "same" if after[0]["answer"]["boot"] == before[0]["boot"] else "different"
    value = "kept" if right(after[0]["answer"]) else "gone"
    server = "same" if meta["server_boot_before"] == meta["server_boot_after"] else "different"
    print(f"CONTROL plain virtax: connection {connection}, boot id {boot}, value {value}")
    moment = "the crash was asked for" if meta["planted"] else "the moment at which nothing was planted"
    print(f"  {folder.name}: {len(before)} answers before and {len(late)} after {moment}; server's boot id {server}; "
          f"a new connection answered {(after[0]['ns'] - crash) / 1e9:.1f} s after it; the machine counts from "
          f"{after[0]['answer']['count']} (it was at {(before + late)[-1]['count']})")
    lost = not alive and boot == "different" and value == "gone" and server == "different"
    return 0 if lost else 1


if __name__ == "__main__":
    if len(sys.argv) >= 7 and sys.argv[1] == "ask":
        ask(sys.argv[2], int(sys.argv[3]), float(sys.argv[4]), sys.argv[5], sys.argv[6], "--again" in sys.argv[7:])
    elif len(sys.argv) == 3 and sys.argv[1] == "check":
        sys.exit(check(sys.argv[2]))
    else:
        sys.exit(__doc__)
