# SPDX-License-Identifier: Apache-2.0
# runs outside: hear.py <address> <port> <seconds>: one connection held, one line for each gap over 200 ms
import socket, sys, time
s = socket.create_connection((sys.argv[1], int(sys.argv[2])), 5); s.settimeout(40)
f = s.makefile(); begin = time.time(); last = None; lost = 0; first = None
def at(t): return time.strftime('%H:%M:%S', time.gmtime(t)) + f'.{int(t%1*1000):03d}'
while time.time() - begin < float(sys.argv[3]):
    line = f.readline()
    if not line: print('ENDED', at(time.time())); break
    now = time.time(); boot, clock, n = line.split(); n = int(n); clock = float(clock)
    first = first or line.strip()
    if last:
        if n != last[1] + 1: lost += 1; print('LOST', last, line.strip())
        if now - last[0] > 0.2: print(f'silent from {at(last[0])} for {now-last[0]:.3f} s, the guest\'s own clock went {clock-last[2]:.3f} s, next number {n}', flush=True)
    last = (now, n, clock)
print('first', first); print('last ', line.strip(), 'lost', lost, 'at', at(time.time()))
