"""What callers of two public ports hear while a server crashes and comes back. See late.sh.

late.py probe <address> <listed port> <late port>
    opens a new connection to each port every 50 ms, also while others still wait, and prints for each when it began,
    how long it took and what it heard. Ends 5 s after both ports answered again, or with 1 after 5 minutes.
late.py judge <what probe printed> <when the crash was> <listed port> <late port>
late.py fact <commit> <result folder>...
    the number for results/facts.json, out of rounds that passed
"""

import json
import re
import socket
import statistics
import sys
import threading
import time
from pathlib import Path

EVERY = 0.05
# A caller that hears nothing for so long gives up here. Its program would try again.
PATIENCE = 0.5
MOST = 300


def ask(address, port):
    try:
        with socket.create_connection((address, port), PATIENCE) as connection:
            connection.settimeout(PATIENCE)
            heard = connection.recv(100).decode().strip()
            return heard or "nothing said"
    except TimeoutError:
        return "silence"
    except ConnectionRefusedError:
        return "refused"
    except OSError as error:
        return type(error).__name__


def probe(address, *ports):
    begin, dead, back = time.monotonic(), {}, {}
    printing = threading.Lock()

    def one(port):
        asked = time.monotonic()
        heard = ask(address, port)
        with printing:
            print(port, f"{asked:.3f} {time.monotonic() - asked:.3f}", heard.replace(" ", "-"), flush=True)
            if len(heard) != 36:
                dead.setdefault(port, asked)
                back.pop(port, None)
            elif port in dead and asked > dead[port]:
                back.setdefault(port, asked)

    while time.monotonic() - begin < MOST:
        for port in ports:
            threading.Thread(target=one, args=(int(port),), daemon=True).start()
        time.sleep(EVERY)
        if len(back) == len(ports) and time.monotonic() > max(back.values()) + 5:
            return
    sys.exit(1)


def judge(lines, crash, listed, late):
    """The reasons against a pass, and for each port the seconds from the crash until its first answer after it."""
    asked = {port: [] for port in (listed, late)}
    for line in lines:
        port, at, took, heard = line.split()
        asked[port].append((float(at), float(took), heard))
    wrong, answered = [], {}
    boots = {heard for all_of in asked.values() for _, _, heard in all_of if len(heard) == 36}
    if len(boots) != 1:
        wrong.append(f"{len(boots)} starts of the machine answered, and it had to be one")
    for port, name in ((listed, "listed"), (late, "late")):
        answers = [at + took for at, took, heard in asked[port] if len(heard) == 36]
        silent = [at for at, _, heard in asked[port] if len(heard) != 36 and at > crash]
        if not any(at < crash for at in answers) or not silent or max(answers, default=0) < max(silent):
            wrong.append(f"{name}: it had to answer, then be silent, then answer again")
            continue
        answered[name] = min(at for at in answers if at > min(silent)) - crash
        others = {heard for at, _, heard in asked[port] if at > crash and len(heard) != 36} - {"silence"}
        if others:
            wrong.append(f"{name}: its callers heard {', '.join(sorted(others))}")
    return wrong, answered


def fact(commit, folders):
    longer = []
    for folder in map(Path, folders):
        listed, late = re.findall(r"port (\d+) is", (folder / "round.txt").read_text())
        crash = float((folder / "crash.txt").read_text().split()[1])
        wrong, answered = judge((folder / "heard.txt").read_text().splitlines(), crash, listed, late)
        if wrong:
            sys.exit(f"{folder}: {wrong[0]}")
        longer.append(answered["late"] - answered["listed"])
    return {
        "id": "network-late-port",
        "value": round(statistics.median(longer), 2),
        "unit": "s that callers of a port that was not in the list yet waited longer than those of one that was",
        "n": len(longer),
        "worst": round(max(longer), 2),
        "commit": commit,
        "run": "tests/rounds/late.sh 2",
    }


def main(words):
    match words:
        case ["probe", address, listed, late]:
            probe(address, listed, late)
        case ["judge", heard, crash, listed, late]:
            crash = float(Path(crash).read_text().split()[1])
            wrong, answered = judge(Path(heard).read_text().splitlines(), crash, listed, late)
            for name, after in answered.items():
                print(f"{name}: the first new caller was answered {after:.2f} s after the crash")
            if len(answered) == 2:
                print(f"the port that was not in the list waited {answered['late'] - answered['listed']:.2f} s longer")
            print(*(f"  {reason}" for reason in wrong), "FAIL" if wrong else "PASS", sep="\n")
            sys.exit(bool(wrong))
        case ["fact", commit, *folders] if folders:
            print("FACT", json.dumps(fact(commit, folders)))
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
