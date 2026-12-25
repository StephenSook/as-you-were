# Only on this branch. Whether the computer under the servers itself stood still: says each pause of its own clock over 0.3 s,
# by the clock of plain.py, and once a second how much of its processors somebody else took (steal). Every five seconds also
# how long its programs waited for processors, memory and drives, what it swapped, and what its drives did.
import time

last = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
said = more = last


def words(path, wanted=None):
    with open(path) as f:
        return " ".join(" ".join(line.split()) for line in f if wanted is None or line.split(":")[0].split()[0] in wanted)


while True:
    time.sleep(0.05)
    now = time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)
    if now - last > 300_000_000:
        print(f"PAUSE {last} {(now - last) / 1e9:.3f}", flush=True)
    if now - said > 1_000_000_000:
        said = now
        with open("/proc/stat") as f:
            print("STAT", now, f"{time.time():.3f}", f.readline().strip(), flush=True)
    if now - more > 5_000_000_000:
        more = now
        for name in ("cpu", "memory", "io"):
            print("WAITS", now, name, words(f"/proc/pressure/{name}"), flush=True)
        print("MEMORY", now, words("/proc/meminfo", {"MemFree", "MemAvailable", "Dirty", "Writeback", "SwapTotal", "SwapFree"}), flush=True)
        print("SWAP", now, words("/proc/vmstat", {"pswpin", "pswpout", "pgmajfault", "allocstall_normal"}), flush=True)
        with open("/proc/diskstats") as f:
            for line in f:
                if line.split()[2].startswith(("sd", "nvme", "vd")):
                    print("DRIVE", now, " ".join(line.split()[2:]), flush=True)
    last = now
