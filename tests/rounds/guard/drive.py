"""drive.py <file> <times>: how long 4 KiB at the end of a file take this computer's own drive until they are on it, and the same
into the middle of a file that is there already."""
import os
import sys
import time

name, times = sys.argv[1], int(sys.argv[2])
file = os.open(name, os.O_CREAT | os.O_RDWR | os.O_EXCL)
for what in ("at the end", "in place"):
    took = []
    for n in range(times):
        began = time.monotonic_ns()
        os.pwrite(file, os.urandom(4096), n * 4096)
        os.fdatasync(file)
        took.append((time.monotonic_ns() - began) / 1e6)
    took.sort()
    print(f"{times} writes of 4 KiB {what}, each on the drive before the next: middle {took[times // 2]:.2f} ms, 9 of 10 under {took[times * 9 // 10]:.2f} ms, longest {took[-1]:.2f} ms")
os.close(file)
