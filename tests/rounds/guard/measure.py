"""On the calling server: measure.py <folder> <turns> <what starts exits.sh on the server> <name=address:port:pid>...
The pid is that of the machine's monitor. With "?" for it, it is found: the monitor whose exits grow while this machine alone is asked, and who.json says which.
One connection to each machine, opened once. In each turn every machine does the same six things, one machine after the other; the next turn begins with
another machine and goes the other way round. Before and after each thing the numbers of KVM for that machine are read. One row for each thing, nothing left out."""
import json, os, random, socket, subprocess, sys, time
folder, turns, reader, *machines = sys.argv[1:]
WORK = [("rest", "2"), ("start", "20"), ("answer", os.environ.get("ANSWERS", "3000")), ("write", "300"), ("loop", "2"), ("start-again", "20")]
clock = lambda: time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
kvm = subprocess.Popen(reader, shell=True, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1)
def exits(pid):
    kvm.stdin.write(pid + "\n"); kvm.stdin.flush(); got = {}
    for line in kvm.stdout:
        if line == "END\n": return got
        name, n = line.split(); got[name] = int(n)
    raise SystemExit("the reader of KVM's numbers ended")
open_ = {}
for m in machines:
    name, rest = m.split("="); address, port, pid = rest.rsplit(":", 2)
    s = socket.create_connection((address, int(port)), 20); s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1); s.settimeout(120); open_[name] = (s, s.makefile("rb"), pid)
def ask(name, line):
    s, f, _ = open_[name]; a = clock(); s.sendall(line + b"\n"); said = f.readline(); return said, clock() - a
os.makedirs(folder, exist_ok=True); rows = open(f"{folder}/rows.jsonl", "x", buffering=1); names = list(open_); who = {}
for name in names:
    s, f, pid = open_[name]; seen = []
    for _ in range(2 if pid == "?" else 0):
        before = exits("all"); ask(name, b"start 20"); [ask(name, b".") for _ in range(1000)]; after = exits("all")
        grown = sorted(((after[p] - before.get(p, 0), p) for p in after), reverse=True); seen.append(grown[0][1])
        if len(grown) > 1 and grown[0][0] < 5 * grown[1][0]: raise SystemExit(f"{name}: it is not clear which monitor it has: {grown[:3]}")
    if seen:
        if seen[0] != seen[1]: raise SystemExit(f"{name}: two answers for its monitor: {seen}")
        pid = seen[0]; open_[name] = (s, f, pid)
    who[name] = pid
if len(set(who.values())) != len(who): raise SystemExit(f"two machines, one monitor: {who}")
json.dump(who, open(f"{folder}/who.json", "w")); print(who, flush=True)
for name in names: ask(name, b"start 5"); ask(name, b"write 20"); [ask(name, b".") for _ in range(200)]
for turn in range(int(turns)):
    at = turn // 2 % len(names); order = (names[at:] + names[:at])[::1 if turn % 2 == 0 else -1]
    for place, name in enumerate(order):
        for what, number in WORK:
            before = exits(open_[name][2]); a = clock()
            if what == "answer": said = [ask(name, b".")[1] for _ in range(int(number))]
            else: said = json.loads(ask(name, f"{what.split('-')[0]} {number}".encode())[0])
            took = clock() - a; after = exits(open_[name][2])
            rows.write(json.dumps(dict(turn=turn, place=place, name=name, what=what, took_ns=took, said=said, kvm={k: after[k] - before.get(k, 0) for k in after}, kvm_now={k: after[k] for k in after if k.startswith("pages_")})) + "\n")
print("done", turns, "turns", len(names), "machines")
