#!/usr/bin/env python3
"""look.py <folder of the server> <file> <mark>: beside rounds with a usual restart. For each reset of the server it writes down how long
the firmware and Linux took to speak on the console. When nothing comes, it writes down what each processor does and whether the
firmware can be read, and then resets the server by hand. It ends when <mark> is there, and has a monitor of QEMU for itself (qemu).

A hang: 25 s after a reset nothing new on the console, or 120 s after it no Linux that begins."""
import json
import pathlib
import select
import socket
import sys
import time

folder, out, mark = map(pathlib.Path, sys.argv[1:4])
FLASH, BYTES = 0xFFFFFFC0, 64
WORDS = ["info status", "info registers -a", "info lapic 0", "info lapic 1", "xp /64xb 0xffffffc0", "xp /32xb 0xffff0", "xp /64xw 0",
         "xp /32xw 0xffc84000", "info mtree -f", "info mtree", "info cpus", "info irq"]


def say(text):
    with open(out, "a") as file:
        file.write(f"{time.strftime('%H:%M:%S', time.gmtime())}.{int(time.time() % 1 * 1000):03} {text}\n")


class Monitor:
    def __init__(self):
        self.socket = socket.socket(socket.AF_UNIX)
        self.socket.connect(str(folder / "qmp2"))
        self.rest, self.events = b"", []
        self.line(10)
        self.ask("qmp_capabilities")

    def line(self, seconds):
        end = time.monotonic() + seconds
        while b"\n" not in self.rest:
            if not select.select([self.socket], [], [], max(0, end - time.monotonic()))[0]:
                return None
            got = self.socket.recv(1 << 16)
            if not got:
                raise EOFError
            self.rest += got
        one, self.rest = self.rest.split(b"\n", 1)
        return json.loads(one)

    def ask(self, what, **with_):
        self.socket.sendall(json.dumps({"execute": what, "arguments": with_}).encode() + b"\n")
        while (said := self.line(20)) is not None:
            if "event" in said:
                self.events.append(said)
            else:
                return said.get("return", said)
        raise EOFError("no answer")

    def human(self, words):
        return self.ask("human-monitor-command", **{"command-line": words})


def flash(monitor):
    """The last bytes of the firmware as a device would read them: without a word to any processor."""
    file = folder / "look.bin"
    said = monitor.ask("pmemsave", val=FLASH, size=BYTES, filename=str(file))
    return file.read_bytes().hex() if said == {} else str(said)


def console():
    return (folder / "console.txt").stat().st_size


def begins(place):
    with open(folder / "console.txt", "rb") as file:
        file.seek(place)
        return b"Linux version" in file.read()


def hung(monitor, why):
    say(f"HANG: {why}")
    with open(out, "a") as file:
        for words in [*WORDS, "info registers -a"]:
            file.write(f"== {words}\n{monitor.human(words)}\n")
        file.write(f"== the last bytes of the firmware: {flash(monitor)}\n")
        # What the processor ran in, and all of the firmware as it can be read now.
        for name, place, size in ("low.bin", 0, 1 << 20), ("firmware.bin", (1 << 32) - (4 << 20), 4 << 20):
            file.write(f"== {name}: {monitor.ask('pmemsave', val=place, size=size, filename=str(out.with_name(f'{int(time.time())}-{name}')))}\n")
        time.sleep(1)
    say("reset by hand")
    monitor.human("system_reset")
    # QEMU stops a server for good when a processor runs into what KVM cannot do. A reset alone does not start it again.
    if "paused" in monitor.human("info status"):
        say("QEMU had stopped it: started again")
        monitor.ask("cont")


def watch(monitor):
    was, reset, place, spoke = flash(monitor), None, 0, None
    say(f"a server, the last bytes of its firmware: {was}")
    turn = 0
    while not mark.exists():
        said = monitor.line(1)
        if said and "event" in said:
            monitor.events.append(said)
        for event in monitor.events:
            data = event.get("data", {})
            at = event["timestamp"]["seconds"] + event["timestamp"]["microseconds"] / 1e6
            if event["event"] in ("RESET", "SHUTDOWN", "WATCHDOG", "STOP", "RESUME", "GUEST_PANICKED", "GUEST_CRASHLOADED"):
                say(f"event {event['event']} {json.dumps(data)}, {time.time() - at:.3f} s ago")
            if event["event"] == "RESET":
                if reset is not None:
                    say(f"NOT USUAL: another reset {time.monotonic() - reset:.1f} s after the one before, and no Linux between them")
                reset, place, spoke = time.monotonic(), console(), None
        monitor.events.clear()
        turn += 1
        if turn % 3 == 0 and (now := flash(monitor)) != was:
            say(f"the last bytes of the firmware are others now: {now}")
            was = now
        if reset is None:
            continue
        gone = time.monotonic() - reset
        if spoke is None and console() > place:
            spoke = gone
        if begins(place):
            say(f"a usual start: the console spoke {spoke or 0:.0f} s after the reset, Linux began {gone:.0f} s after it")
            reset = None
        elif spoke is None and gone > 25 or gone > 120:
            hung(monitor, f"{gone:.0f} s after the reset, the console {'said nothing' if spoke is None else f'spoke after {spoke:.0f} s'}")
            reset = None


while not mark.exists():
    try:
        watch(Monitor())
    except (OSError, EOFError, ValueError, KeyError) as error:
        say(f"no monitor: {error!r}")
        time.sleep(2)
say("over")
