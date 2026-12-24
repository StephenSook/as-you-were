#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# The server's own watchdog before each crash and each restart of a real server: a server that hangs then starts again by
# itself. It ends with an error when it is not certain that the watchdog runs, and then nothing may be crashed.
# usage, as root on that server:
#   watchdog.py crash <seconds>      through the driver, as a server's own watchdog runs. After the crash the second Linux has
#                                    this long to take it over
#   watchdog.py restart <seconds>    without the driver: Linux stops a watchdog that it knows before it stops the devices,
#                                    and that is where a server can hang. This one runs on until the new start, and also
#                                    over a crash until somebody stops it or loads the driver, which stops it by that alone
#   watchdog.py off                  stops it. The driver stays where it was loaded before, and in a second Linux
# It knows the watchdog in AMD's chipsets (driver sp5100_tco), and refuses every other one.
import fcntl
import mmap
import os
import re
import struct
import subprocess
import sys
import time

DRIVER = "sp5100_tco"
SETTIMEOUT = 0xC0045706
# The two registers as the driver has them (drivers/watchdog/sp5100_tco.h): control, and the seconds that are left.
RUNS, FIRED, POWER_OFF, DISABLED, TRIGGER = 1, 2, 4, 8, 128


def modprobe(*words: str) -> None:
    subprocess.run(["modprobe", *words, DRIVER], check=True)


class Registers:
    def __init__(self, address: int) -> None:
        with open("/dev/mem", "r+b", buffering=0) as memory:
            self.page = mmap.mmap(memory.fileno(), mmap.PAGESIZE, offset=address)
        self.words = memoryview(self.page).cast("I")

    def left(self) -> int:
        """The seconds that are left, or -1 when it does not run or would not start the server again."""
        control = self.words[0]
        return self.words[1] if control & RUNS and not control & (DISABLED | POWER_OFF) else -1

    def start(self, seconds: int) -> None:
        self.words[1] = seconds
        self.words[0] = self.words[0] & ~(FIRED | POWER_OFF) | RUNS
        self.words[0] = self.words[0] | TRIGGER


def address() -> int:
    """Where the driver found the registers: its entry in the list of what is where in memory, with the driver's word."""
    with open("/proc/iomem") as places:
        found = [int(m[1], 16) for m in re.finditer(r"^\s*([0-9a-f]+)-[0-9a-f]+ : SB800 TCO$", places.read(), re.M)]
    if len(found) != 1 or not found[0]:
        sys.exit(f"watchdog.py: {DRIVER} has {len(found)} places in /proc/iomem, and one is right")
    return found[0]


def certain(registers: Registers, seconds: int) -> int:
    before = registers.left()
    time.sleep(2.5)
    after = registers.left()
    if not 0 < after < before <= seconds:
        sys.exit(f"watchdog.py: it does not count down ({before} s, then {after} s of {seconds}). NOTHING MAY BE CRASHED")
    return after


def main() -> None:
    word, seconds = sys.argv[1], int(sys.argv[2]) if len(sys.argv) == 3 else 0
    if word not in ("crash", "restart", "off") or (word != "off" and not 30 <= seconds <= 3600):
        sys.exit("usage: watchdog.py crash|restart <30 to 3600 seconds>, or watchdog.py off")
    # A second Linux loads it for its own restart, maybe only a moment from now.
    loaded = os.path.exists(f"/sys/module/{DRIVER}") or os.path.exists("/proc/vmcore")
    modprobe()
    registers = Registers(address())
    if word == "crash":
        device = os.open("/dev/watchdog0", os.O_WRONLY)
        given = struct.unpack("i", fcntl.ioctl(device, SETTIMEOUT, struct.pack("i", seconds)))[0]
        # Closed without the letter V: it runs on, and nothing asks for more time.
        os.close(device)
        if given != seconds:
            sys.exit(f"watchdog.py: asked for {seconds} s and got {given}")
    else:
        # The driver stops it when it goes.
        with open("/dev/watchdog0", "wb", buffering=0) as device:
            device.write(b"V")
        if word == "restart" or not loaded:
            modprobe("-r")
        if word == "off":
            print("off" if registers.left() < 0 else sys.exit("watchdog.py: it still runs"))
            return
        registers.start(seconds)
    print(f"runs, {certain(registers, seconds)} s left")


if __name__ == "__main__":
    main()
