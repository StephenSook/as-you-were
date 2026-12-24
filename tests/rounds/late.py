"""What callers of two public ports hear while a server crashes and comes back. See late.sh.

late.py probe <address> <listed port> <late port>
    opens a new connection to each port every 50 ms, also while others still wait, and prints for each when it began,
    how long it took and what it heard. Ends 5 s after both ports answered again, or with 1 after 5 minutes.
late.py probe-gone <address> <listed port> <late port>
    the same, but ends 60 s after the first port answered again, whatever becomes of the second
late.py judge <how many machines> <what probe printed> <when the crash was> <listed port> <late port>
late.py judge-gone <what probe printed> <when the crash was> <listed port> <late port>
    the same when the machine behind the second port did not come back
late.py die <tap of a machine> <tap of another one>
    on the server, as root: the entry of the first machine's net leads to the second one's tap, and the server crashes
late.py fact <commit> <result folder>...
    the number for results/facts.json, out of rounds that passed
"""

import ctypes
import json
import math
import re
import socket
import statistics
import struct
import sys
import threading
import time
from pathlib import Path

EVERY = 0.05
# A caller that hears nothing for so long gives up here. Its program would try again.
PATIENCE = 0.5
MOST = 300
# So long after the first port the second one is looked at when its machine did not come back.
LOOK = 60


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


def probe(address, *ports, gone=False):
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
        if len(back) == len(ports) and not gone and time.monotonic() > max(back.values()) + 5:
            return
        if gone and time.monotonic() > back.get(int(ports[0]), begin + MOST) + LOOK:
            return
    sys.exit(1)


def die(whose, other):
    numbers = [int(Path(f"/sys/class/net/{tap}/ifindex").read_text()) for tap in (whose, other)]
    libc = ctypes.CDLL(None, use_errno=True)

    def bpf(command, *words, form="IxxxxQQQ"):
        attributes = ctypes.create_string_buffer(struct.pack(form, *words))
        done = libc.syscall(321, command, attributes, len(attributes) - 1)
        if done < 0:
            raise OSError(ctypes.get_errno(), f"bpf {command}")
        return done

    path = ctypes.create_string_buffer(b"/sys/fs/bpf/virtax-net/VIRTAX_NETS")
    table = bpf(7, ctypes.addressof(path), 0, 0, form="QII")
    sizes = dict(line.split(":\t") for line in Path(f"/proc/self/fdinfo/{table}").read_text().splitlines())
    key, value = (ctypes.create_string_buffer(int(sizes[size])) for size in ("key_size", "value_size"))
    at, after = 0, ctypes.addressof(key)
    while True:
        bpf(4, table, at, after, 0)  # The next key. Behind the last one there is none, and that is an error.
        at = after
        bpf(1, table, at, ctypes.addressof(value), 0)
        # The number of the tap, and that the machine is on this server.
        if struct.unpack_from("IB", value, 16) == (numbers[0], 1):
            break
    struct.pack_into("I", value, 16, numbers[1])
    with open("/proc/sysrq-trigger", "w") as crash:
        bpf(2, table, at, ctypes.addressof(value), 0)
        crash.write("c")


def judge(lines, crash, listed, late, machines=1):
    """The reasons against a pass, and for each port the seconds from the crash until its first answer after it."""
    asked = {port: [] for port in (listed, late)}
    for line in lines:
        port, at, took, heard = line.split()
        asked[port].append((float(at), float(took), heard))
    wrong, answered = [], {}
    boots = {port: {heard for _, _, heard in all_of if len(heard) == 36} for port, all_of in asked.items()}
    if len(boots[listed] | boots[late]) != machines:
        wrong.append(f"{len(boots[listed] | boots[late])} starts of machines answered, and it had to be {machines}")
    for port, name in ((listed, "listed"), (late, "late")):
        if len(boots[port]) != 1:
            wrong.append(f"{name}: {len(boots[port])} starts of machines answered at this port")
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


def judge_gone(lines, crash, listed, late):
    """The reasons against a pass when the machine behind `late` did not come back, and the seconds until the other one
    answered. Nobody may answer in its place but a new start of it."""
    # Both names are of one port here, so each reason comes twice.
    wrong, answered = judge([line for line in lines if line.split()[0] == listed], crash, listed, listed)
    wrong = [reason for reason in wrong if not reason.startswith("late: ")]
    first = {heard for port, _, _, heard in map(str.split, lines) if port == listed}
    asked = [(float(at), heard) for port, at, _, heard in map(str.split, lines) if port == late]
    # The order to crash takes a moment, and until then all is as before.
    begins = min((at for at, heard in asked if at > crash and len(heard) != 36), default=math.inf)
    before, after = ({heard for at, heard in asked if (at < begins) is early} for early in (True, False))
    if len(before) != 1 or before & first or not after:
        wrong.append("late: one start of its machine had to answer before the crash, and callers had to ask after it")
        return wrong, answered.get("listed")
    if after & (first - {"silence"}):
        wrong.append("late: the other machine answered at this port")
    if after & before:
        wrong.append("late: its machine did not come back, and yet it is there")
    others = {heard for heard in after if len(heard) != 36} - {"silence"}
    if others:
        wrong.append(f"late: its callers heard {', '.join(sorted(others))}")
    return wrong, answered.get("listed")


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
        case ["probe-gone", address, listed, late]:
            probe(address, listed, late, gone=True)
        case ["die", whose, other]:
            die(whose, other)
        case ["judge", machines, heard, crash, listed, late]:
            crash = float(Path(crash).read_text().split()[1])
            wrong, answered = judge(Path(heard).read_text().splitlines(), crash, listed, late, int(machines))
            for name, after in answered.items():
                print(f"{name}: the first new caller was answered {after:.2f} s after the crash")
            if len(answered) == 2:
                print(f"the second port waited {answered['late'] - answered['listed']:.2f} s longer")
            print(*(f"  {reason}" for reason in wrong), "FAIL" if wrong else "PASS", sep="\n")
            sys.exit(bool(wrong))
        case ["judge-gone", heard, crash, listed, late]:
            crash = float(Path(crash).read_text().split()[1])
            wrong, answered = judge_gone(Path(heard).read_text().splitlines(), crash, listed, late)
            if answered is not None:
                print(f"listed: the first new caller was answered {answered:.2f} s after the crash")
            print(*(f"  {reason}" for reason in wrong), "FAIL" if wrong else "PASS", sep="\n")
            sys.exit(bool(wrong))
        case ["fact", commit, *folders] if folders:
            print("FACT", json.dumps(fact(commit, folders)))
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
