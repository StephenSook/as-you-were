# Only on this branch. Whether the computer under the servers itself stood still: says each pause of its own clock over 0.3 s,
# by the clock of plain.py, and once a second how much of its processors somebody else took (steal).
import time

last = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
said = last
while True:
    time.sleep(0.05)
    now = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
    if now - last > 300_000_000:
        print(f"PAUSE {last} {(now - last) / 1e9:.3f}", flush=True)
    if now - said > 1_000_000_000:
        said = now
        with open("/proc/stat") as f:
            print("STAT", now, f"{time.time():.3f}", f.readline().strip(), flush=True)
    last = now
