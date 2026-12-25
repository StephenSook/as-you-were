# In the machine, port 8080, one line in, one line out. "." is answered at once: that is the plain question. Otherwise a word and a number:
# start 20: so many times "python -I -c pass"; write 200: so many times 4096 bytes at the end of a file, synced; loop 2: counts for so many seconds;
# rest 2: does nothing for so many; disks 0: what the machine's own Linux has counted for each of its disks (/sys/block/*/stat). The answer is JSON: ns on the machine's own clock for each single one, or how far it counted and in how many ns.
import json, os, socket, subprocess, sys, threading, time
clock = lambda: time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
def one(what, number, file):
    took = []
    for _ in range(number):
        a = clock()
        if what == "start": subprocess.run([sys.executable, "-I", "-c", "pass"], check=True)
        else: os.write(file, b"x" * 4096); os.fsync(file)
        took.append(clock() - a)
    return took
def loop(seconds):
    n, a = 0, clock(); end = a + int(seconds * 1e9)
    while clock() < end:
        for _ in range(10000): n += 1
    return [n, clock() - a]
def serve(c):
    c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1); f = c.makefile("rb"); file = os.open(sys.argv[2] if len(sys.argv) > 2 else "/written", os.O_CREAT | os.O_WRONLY | os.O_TRUNC)
    for line in f:
        if line == b".\n": c.sendall(line); continue
        what, number = line.split(); what = what.decode()
        if what == "write": os.ftruncate(file, 0); os.lseek(file, 0, 0); os.fsync(file)
        if what == "disks": said = {d: open(f"/sys/block/{d}/stat").read().split() for d in sorted(os.listdir("/sys/block"))}
        else: said = one(what, int(number), file) if what in ("start", "write") else loop(float(number)) if what == "loop" else time.sleep(float(number))
        c.sendall(json.dumps(said).encode() + b"\n")
s = socket.create_server(("", int(sys.argv[1]) if len(sys.argv) > 1 else 8080), backlog=20); print("listening", flush=True)
while True:
    c, _ = s.accept(); threading.Thread(target=serve, args=(c,), daemon=True).start()
