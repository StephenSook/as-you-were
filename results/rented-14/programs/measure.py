# SPDX-License-Identifier: Apache-2.0
"""measure.py of results/rented-cost-1 with one difference: which monitor a machine has is asked up to five times and not once (monitor).
On the calling server: measure.py <folder> <turns> <what starts exits.sh on the server> <name=address:port:pid>...
The pid is the number in the name of the machine's folder in /sys/kernel/debug/kvm: the THREAD of its monitor that made it, not the process. With "?" for it, it is
found: the folder whose exits grow while this machine alone is asked, and who.json says which.
One connection to each machine, opened once. In each turn every machine does the same seven things, one machine after the other; the next turn begins with
another machine and goes the other way round. Before and after each thing the numbers of KVM for that machine are read. One row for each thing, nothing left out.
HALVES=1 in the environment: each turn is made twice, with the guard's two running programs and without them; which comes first changes from turn to turn. A question without
an answer for 15 s, or work without one for 60, ends all with 3, and nothing more is touched: the file SILENT names the machine."""
import json, os, random, socket, subprocess, sys, time
folder, turns, reader, *machines = sys.argv[1:]
WORK = [("rest", "2"), ("start", "20"), ("answer", "3000"), ("write", "300"), ("loop", "2"), ("start-again", "20"), ("exit", "20")]
# SMALL=1: a quarter of each, so that four times as many turns take the same time. Trials showed why: the answers stand on steps (about 77, 95 and 126 us), and one step lasts through hundreds of them.
if os.environ.get("SMALL"): WORK = [("rest", "0.5"), ("start", "5"), ("answer", "750"), ("write", "75"), ("loop", "0.5"), ("start-again", "5"), ("exit", "5")]
clock = lambda: time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
kvm = subprocess.Popen(reader, shell=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
def exits(pid):
    kvm.stdin.write(pid + "\n"); kvm.stdin.flush(); got = {}
    for line in kvm.stdout:
        if line == "END\n":
            if not got: raise SystemExit(f"KVM has no numbers for {pid!r}: it is the thread that made the machine, not the monitor's process")
            return got
        name, n = line.split(); got[name] = int(n)
    raise SystemExit("the reader of KVM's numbers ended")
open_ = {}
for m in machines:
    name, rest = m.split("="); address, port, pid = rest.rsplit(":", 2)
    s = socket.create_connection((address, int(port)), 20); s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1); s.settimeout(120); open_[name] = (s, s.makefile("rb"), pid)
def ask(name, line):
    s, f, _ = open_[name]; s.settimeout(15 if line == b"." else 60); a = clock()
    try: s.sendall(line + b"\n"); said = f.readline()
    except OSError as error: said = b""; why = repr(error)
    else: why = "the connection ended"
    if said: return said, clock() - a
    open(f"{folder}/SILENT", "w").write(f"{name} {line!r} asked at {time.time() - (clock() - a) / 1e9:.3f}, no answer after {(clock() - a) / 1e9:.1f} s: {why}\n"); print("SILENT", name, flush=True); os._exit(3)
os.makedirs(folder, exist_ok=True); rows = open(f"{folder}/rows.jsonl", "x", buffering=1); names = list(open_); who = {}
def monitor(name):
    """The folder of this machine in KVM's numbers: the one whose exits grow most while it alone is asked, two times in a row, each time 5 times as much as the next one's.
    When another machine is busy just then it is not clear. So it is asked up to five times, 10 seconds apart, and each time that was not clear is written down."""
    for time_ in range(1, 6):
        seen, unclear = [], ""
        for _ in range(2):
            before = exits("all"); ask(name, b"start 20"); [ask(name, b".") for _ in range(1000)]; after = exits("all")
            grown = sorted(((after[p] - before.get(p, 0), p) for p in after), reverse=True); seen.append(grown[0][1])
            if len(grown) > 1 and grown[0][0] < 5 * grown[1][0]: unclear = f"it is not clear which monitor it has: {grown[:3]}"; break
        if not unclear and seen[0] == seen[1]: return seen[0]
        print(f"{name}, time {time_}: {unclear or f'two answers for its monitor: {seen}'}", flush=True); time.sleep(float(os.environ.get("APART", 10)))
    raise SystemExit(f"{name}: its monitor was not found in five times")
for name in names:
    s, f, pid = open_[name]
    if pid == "?": pid = monitor(name); open_[name] = (s, f, pid)
    who[name] = pid
if len(set(who.values())) != len(who): raise SystemExit(f"two machines, one monitor: {who}")
json.dump(who, open(f"{folder}/who.json", "w")); print(who, flush=True)
for name in names: ask(name, b"start 5"); ask(name, b"write 20"); ask(name, b"exit 1"); [ask(name, b".") for _ in range(200)]
def guard(word):
    is_ = exits(f"guard {word}"); time.sleep(3)
    if set(is_.values()) != {int(word == "on")}: raise SystemExit(f"the guard is not {word}: {is_}")
halves = [(t, g) for t in range(int(turns)) for g in (("on", "off") if t % 2 == 0 else ("off", "on"))] if os.environ.get("HALVES") else [(t, None) for t in range(int(turns))]
for turn, half in halves:
    if half: guard(half)
    at = turn // 2 % len(names); order = (names[at:] + names[:at])[::1 if turn % 2 == 0 else -1]
    for place, name in enumerate(order):
        for what, number in WORK:
            before = exits(open_[name][2]); a = clock()
            if what == "answer": said = [ask(name, b".")[1] for _ in range(int(number))]
            else: said = json.loads(ask(name, f"{what.split('-')[0]} {number}".encode())[0])
            took = clock() - a; after = exits(open_[name][2])
            rows.write(json.dumps(dict(turn=turn, at=time.time(), guard=half, place=place, name=name, what=what, took_ns=took, said=said, kvm={k: after[k] - before.get(k, 0) for k in after}, kvm_now={k: after[k] for k in after if k.startswith("pages_")})) + "\n")
if halves[0][1]: guard("on")
print("done", turns, "turns", len(names), "machines")
