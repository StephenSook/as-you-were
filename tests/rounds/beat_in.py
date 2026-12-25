"""Runs in the server, as root, with one login for all of it. Puts parts of our build out and in again, and starts raise-watch
and each of its parts by hand at moments that are not on its beat. Each line begins with the server's CLOCK_MONOTONIC, the
clock of systemd's own times. A line of a second (U) says too how many MiB this server read from its drives since its
start, how many it wrote, and how many it has for programs. Usage: beat_in.py <state>..., out of all, no-watch, no-net, hand, whole,
day, parts. Which kind each look was says raise-watch itself, in looked.json. A look of another kind than the state wants is WRONG."""
import fcntl
import glob
import hashlib
import json
import os
import random
import struct
import subprocess
import sys
import threading
import time

LOOKED = "/run/raise/looked.json"
SCALE = float(os.environ.get("BEAT_SCALE", "1"))
printing = threading.Lock()
by_hand = threading.Event()


def put(*words):
    with printing:
        print(f"{time.monotonic():.4f}", *words, flush=True)


def ctl(*words):
    subprocess.run(["systemctl", *words], check=True)


def systemd():
    """Start and end of the last look of raise-watch, in seconds, as systemd wrote them down."""
    said = subprocess.run(["systemctl", "show", "raise-watch.service", "-p", "ExecMainStartTimestampMonotonic", "-p", "ExecMainExitTimestampMonotonic", "-p", "CPUUsageNSec"],
                          check=True, capture_output=True, text=True).stdout
    here = dict(line.split("=", 1) for line in said.split())
    return [int(here[f"ExecMain{x}TimestampMonotonic"]) / 1e6 for x in ("Start", "Exit")], here.get("CPUUsageNSec")


def looked():
    with open(LOOKED) as f:
        return json.load(f)


def plant(**words):
    """What raise-watch will find written by the look before. Into the same file, so its rights stay."""
    here = looked() | words
    with open(LOOKED, "r+") as f:
        f.write(json.dumps(here))
        f.truncate()


def drives():
    """MiB read and written since the start, and MiB of memory that programs can have."""
    with open("/proc/diskstats") as f:
        lines = [x.split() for x in f]
    whole = [x for x in lines if os.path.exists(f"/sys/block/{x[2]}/device")]
    with open("/proc/meminfo") as f:
        free = next(int(x.split()[1]) for x in f if x.startswith("MemAvailable"))
    return f"{sum(int(x[5]) for x in whole) / 2048:.1f} {sum(int(x[9]) for x in whole) / 2048:.1f} {free / 1024:.0f}"


def ticks():
    """The time each second, for the other side to compare the two clocks. Each 20 s one question to systemd: a look comes each 70 s."""
    last, second, whole = None, 0, looked()["looks"]["whole"]
    while True:
        put("U", drives())
        second += 1
        if second % 20 == 0:
            began = time.monotonic()
            (start, end), spent = systemd()
            if start and end >= start and (start, end) != last:
                last = start, end
                now = looked()["looks"]
                if not by_hand.is_set():
                    put("RUN", "timer" if now["whole"] == whole else "timer-whole", f"{start:.4f} {end:.4f}", f"cpu={spent}")
                    if now["whole"] != whole:
                        put("BECAUSE", now["because"])
                whole = now["whole"]
            put("RUN", "asking-systemd", f"{began:.4f} {time.monotonic():.4f}")
        time.sleep(1)


def files():
    names = [x for x in glob.glob("/usr/lib/raise/*") if os.path.isfile(x)]
    return names + glob.glob("/usr/local/bin/virtax*") + [f"/boot/vmlinuz-{os.uname().release}"]


def hashes():
    for name in files():
        with open(name, "rb") as f:
            hashlib.file_digest(f, "sha256")


def kernel_names():
    """raise loaded asks the kernel each time where its things are."""
    for name in "/proc/kallsyms", "/sys/kernel/btf/vmlinux":
        with open(name, "rb") as f:
            f.read()


def second_linux():
    """The memory of the second Linux through /proc/kcore, 100 MiB at once: raise loaded reads what is loaded there and counts its hash."""
    with open("/proc/iomem") as f:
        start = next(int(line.split("-")[0], 16) for line in f if "Crash kernel" in line)
    with open("/proc/kcore", "rb", buffering=0) as core:
        head = core.read(64)
        table, count = struct.unpack_from("<Q", head, 32)[0], struct.unpack_from("<H", head, 56)[0]
        for number in range(count):
            kind, _, place, _, physical, size = struct.unpack("<IIQQQQ", os.pread(core.fileno(), 56, table + number * 56)[:40])
            if kind == 1 and physical <= start < physical + size:
                got, left = 0, 100 << 20
                while left:
                    part = len(os.pread(core.fileno(), left, place + start - physical + got))
                    if not part:
                        raise SystemExit("nothing more in /proc/kcore")
                    got, left = got + part, left - part
                return
    raise SystemExit("the second Linux' memory is not in /proc/kcore")


def cards():
    """raise loaded asks each card itself whether it may write, 200 times here so that it can be seen at all."""
    for _ in range(200):
        for name in glob.glob("/sys/bus/pci/devices/*/config"):
            with open(name, "rb", buffering=0) as f:
                os.pread(f.fileno(), 2, 4)


def module():
    """raise loaded asks virtax's module whether it is ready (raise/state/src/device.rs, ready), and it says which machines it
    keeps. 200 times each. An entry of a machine's processor would stand still if it waited for the same lock."""
    keep = 3 << 30 | 16 << 16 | ord("x") << 8 | 65
    for _ in range(200):
        with open("/dev/virtax-crash", "rb+", buffering=0) as f:
            said = bytearray(struct.pack("<QiI", 0, f.fileno(), 0))
            fcntl.ioctl(f, keep, said)
        with open("/sys/module/virtax_host/parameters/crash_kept") as f:
            f.read()


PARTS = {
    "nothing": lambda: time.sleep(2),
    "60-programs": lambda: [subprocess.run(["/bin/true"], check=True) for _ in range(60)],
    "hashes": hashes,
    "kernel-names": kernel_names,
    "second-linux": second_linux,
    "cards": cards,
    "module": module,
    "bpf-reads": lambda: subprocess.run(["/usr/lib/raise/raise-net", "status", "/keep/raise/net.json"], stdout=subprocess.DEVNULL),
    "raise-loaded": lambda: subprocess.run(["/usr/lib/raise/raise", "loaded"], stdout=subprocess.DEVNULL),
    "systemd-unit": lambda: subprocess.run(["systemd-run", "--wait", "--quiet", "/bin/true"], check=True),
}


def run(name, what):
    time.sleep(random.uniform(8, 16) * SCALE)
    began = time.monotonic()
    what()
    ended = time.monotonic()
    put("RUN", name, f"{began:.4f} {ended:.4f}")


def look(kind):
    """One look by hand at a moment drawn by chance, and whether it was of the kind that is wanted."""
    time.sleep(random.uniform(8, 16) * SCALE)
    if kind == "whole":
        plant(doubt="planted: a look at everything")
    before = looked()
    # It ends with 1 when this server is not protected, and that has to be seen here.
    code = subprocess.run(["systemctl", "start", "raise-watch.service"]).returncode
    after = looked()
    (start, end), spent = systemd()
    more = after["looks"]["whole"] - before["looks"]["whole"]
    put("RUN", kind, f"{start:.4f} {end:.4f}", f"cpu={spent}", f"part={before['parts']}")
    if code or (kind != "settle" and (more > 0) != (kind == "whole")):
        put("WRONG", kind, f"ended with {code}, {more} looks at everything, because {after['looks']['because']}")
    return more, after


def settle():
    """What another state left behind may ask for one more look at everything, and that one belongs to neither."""
    for _ in range(6):
        if not look("settle")[0]:
            return
    put("WRONG", "settle", "six looks one after the other were at everything")


def state(name):
    if name in ("all", "hand", "whole", "day", "no-watch"):
        ctl("stop", "raise-watch.timer")
        by_hand.set()
        settle()
    if name == "all":
        by_hand.clear()
        ctl("start", "raise-watch.timer")
        put("STATE", "all")
        time.sleep(600 * SCALE)
    elif name == "no-watch":
        ctl("stop", "raise-watch.timer")
        put("STATE", "no-watch")
        time.sleep(380 * SCALE)
    elif name == "no-net":
        # On one connection, and four times one after the other: does the middle answer change at once?
        ctl("stop", "raise-watch.timer")
        for turn in 1, 2:
            ctl("stop", "raise-net.service")
            put("STATE", f"no-net-{turn}")
            time.sleep(75 * SCALE)
            ctl("start", "raise-net.service")
            put("STATE", f"net-{turn}")
            time.sleep(75 * SCALE)
    elif name == "hand":
        put("STATE", "hand")
        for _ in range(10):
            look("hand")
    elif name == "whole":
        put("STATE", "whole")
        for _ in range(10):
            look("whole")
    elif name == "day":
        # The look that comes once a day in parts, now. What says that it is over is that the next one has a time again.
        plant(due_ms=1, parts=0)
        put("STATE", "day")
        for _ in range(30):
            if look("day")[1]["due_ms"] != 1:
                break
        else:
            put("WRONG", "day", "thirty looks, and it has not come to its end")
    elif name == "parts":
        ctl("stop", "raise-watch.timer")
        put("STATE", "parts")
        todo = [name for name in PARTS for _ in range(4)]
        random.shuffle(todo)
        for one in todo:
            run(one, PARTS[one])
    put("END", name)
    by_hand.clear()


if not os.path.exists(LOOKED):  # the first look of a start is one at everything, and none was made yet
    ctl("start", "raise-watch.service")
threading.Thread(target=ticks, daemon=True).start()
time.sleep(3)
for one in sys.argv[1:]:
    state(one)
ctl("start", "raise-watch.timer")
put("DONE")
