#!/usr/bin/env python3
"""What a server works with, and how fast each part of it is. The load in busy.py makes and compares its bytes, so a slow
processor and a slow drive look the same there, and it shares both with the load of server.sh.

  how.py speed <nvme drive>     the drive with readers alone, and one processor
  how.py settings <nvme drive>  each setting of this Linux that could matter, a line each, to be held against another one's
  how.py beside <words...>      runs that, and says then what all loads together got from each drive and card in that time, and how
                                long the processors worked for each of them
"""

import mmap
import os
import re
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SECONDS = 4


def text(path):
    try:
        return Path(path).read_text().strip()
    except OSError as error:
        return error.strerror


def reads(path, piece, worker, end):
    file, back, done = os.open(path, os.O_RDONLY | os.O_DIRECT), mmap.mmap(-1, piece), 0
    many = os.lseek(file, 0, os.SEEK_END) // piece
    while time.monotonic() < end:
        done += os.preadv(file, [back], (worker * many // 4 + done // piece * 7919) % many * piece) // piece * piece
    os.close(file)
    return done


def drive(path, piece, workers):
    end = time.monotonic() + SECONDS
    with ThreadPoolExecutor(workers) as pool:
        return sum(one.result() for one in [pool.submit(reads, path, piece, n, end) for n in range(workers)]) / SECONDS


def turns(does):
    end, done = time.monotonic() + 1, 0
    while time.monotonic() < end:
        does()
        done += 1
    return done


def used():
    names = "user", "nice", "system", "idle", "iowait", "irq", "softirq", "steal"
    return dict(zip(names, map(int, Path("/proc/stat").read_text().splitlines()[0].split()[1:])))


def moved():
    """MiB of each drive and card since the start, and seconds of the processors for each load."""
    each = {}
    for line in Path("/proc/diskstats").read_text().splitlines():
        name, numbers = line.split()[2], line.split()[3:]
        if re.fullmatch(r"nvme\d+n\d+|vd[a-z]|sd[a-z]", name):
            each[f"{name} read"], each[f"{name} written"] = int(numbers[2]) >> 11, int(numbers[6]) >> 11
    for card in Path("/sys/class/net").iterdir():
        for way in ("rx", "tx"):
            each[f"{card.name} {way}"] = int(text(card / f"statistics/{way}_bytes")) >> 20
    for unit in [*Path("/sys/fs/cgroup").glob("*.slice/*"), *Path("/sys/fs/cgroup/user.slice").glob("*/*")]:
        found = re.search(r"^usage_usec (\d+)", text(unit / "cpu.stat"), re.M)
        if found:
            each[f"seconds of {unit.name}"] = int(found[1]) // 1_000_000
    return each


def beside(words):
    before, spent, begun = moved(), used(), time.monotonic()
    code = subprocess.run(words).returncode
    seconds = time.monotonic() - begun
    now = moved()
    more = {name: now[name] - before.get(name, 0) for name in now}
    print(f"beside: {seconds:.0f} s, all loads: " + ", ".join(f"{name} {many}" for name, many in sorted(more.items()) if many > 0))
    spent = {name: many - spent[name] for name, many in used().items()}
    print("beside: " + ", ".join(f"{name} {100 * many / sum(spent.values()):.0f} %" for name, many in spent.items() if many))
    return code


def settings(path):
    for word in sorted(text("/proc/cmdline").split()):
        print(f"set: line {word}")
    for name in ("MemTotal", "MemFree", "DirectMap4k", "DirectMap2M", "DirectMap1G"):
        print("set: " + (re.search(rf"^{name}:.*", text("/proc/meminfo"), re.M) or [f"{name}: none"])[0])
    for line in text("/proc/buddyinfo").splitlines():
        print(f"set: free pieces {' '.join(line.split())}")
    disk, its = Path("/sys/block", path.name), Path("/sys/class/nvme", re.match(r"nvme\d+", path.name)[0])
    parts = [*disk.glob("queue/*"), *disk.glob("queue/*/*"), *disk.glob("mq/*/*"), *its.glob("*")]
    parts += Path("/sys/devices/system/cpu").glob("vulnerabilities/*")
    parts += [*Path("/sys/kernel/mm").glob("transparent_hugepage/*"), *Path("/sys/kernel/mm").glob("transparent_hugepage/*/*")]
    parts += [*Path("/sys/devices/system/clocksource/clocksource0").glob("*"), *Path("/sys/class/iommu").glob("*/*/*")]
    parts += Path("/sys/kernel/debug/sched").glob("*")
    parts += [one for one in Path("/sys/module").glob("*/parameters/*")]
    parts += [one for one in Path("/proc/sys/kernel").glob("*")] + [one for one in Path("/proc/sys/vm").glob("*")]
    for one in sorted(parts):
        if one.is_file() and one.stat().st_mode & 0o400:
            try:
                shown = "".join(sign if sign.isprintable() else "?" for sign in " ".join(one.read_text().split()))
                print(f"set: {one} = {shown[:300]}")
            except (OSError, UnicodeDecodeError) as error:
                print(f"set: {one}: {type(error).__name__}")
    for line in text("/proc/interrupts").splitlines()[1:]:
        number, name = line.split(":")[0].strip(), " ".join(line.split()[-2:])
        if number.isdigit():
            goes = text(f"/proc/irq/{number}/effective_affinity_list")
            print(f"set: interrupt {name}: may go to {text(f'/proc/irq/{number}/smp_affinity_list')}, goes to {goes}: {' '.join(line.split()[1:])}")


if sys.argv[1] == "beside":
    sys.exit(beside(sys.argv[2:]))
path = Path(sys.argv[2])
if sys.argv[1] == "settings":
    sys.exit(settings(path))
its = Path("/sys/class/nvme", re.match(r"nvme\d+", path.name)[0])
card = (its / "device").resolve()
print(f"how: processors {os.cpu_count()}, clock {text('/sys/devices/system/clocksource/clocksource0/current_clocksource')},"
      f" ways to the drive {text(its / 'queue_count')}, card {card.name},"
      f" its addresses {text(card / 'iommu_group/type')}, in use {text('/sys/kernel/debug/swiotlb/io_tlb_used')} of the bounce buffers")
for line in subprocess.run(["dmesg"], capture_output=True, text=True).stdout.splitlines():
    if re.search(r"iommu: (Default|DMA)|AMD-Vi|bounce|clocksource: (Switched|timekeeping|Marking)", line, re.I):
        print(f"how: {line}")
print(f"how: one processor makes {turns(lambda: os.urandom(1 << 20))} MiB of random bytes a second and asks {turns(os.getppid)} times")
for piece, workers in (1 << 20, 1), (1 << 20, 4), (4096, 1), (4096, 4):
    before = used()
    speed = drive(path, piece, workers)
    spent = {name: many - before[name] for name, many in used().items()}
    every = sum(spent.values()) or 1
    print(f"how: {workers} readers of {piece >> 10} KiB: {speed / (1 << 20):.1f} MiB a second; "
          + ", ".join(f"{name} {100 * many / every:.0f} %" for name, many in spent.items() if 100 * many / every >= 1))
