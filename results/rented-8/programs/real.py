#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Crash after crash of one REAL server with no restart in between: tests/chain/chain.py, on a rented server.

  real.py plan --seed <n> --crashes <n>
  real.py try <new folder> ...       everything but a crash, and the look at the server's memory with one byte changed on purpose
  real.py plant <new folder> ...     no crash either: the machine changes one byte of its own memory, and its look has to find it
  real.py row <new folder> --server 2 --caller <address> --last <seconds since 1970> --seed <n> --crashes <n>
  real.py control <new folder> ...   two crashes with the word `off` in /etc/raise/grow. The server has to stay unprotected after the
                                     first, and with the second the machine and both connections have to be lost

tests/chain/chain.py, tests/hundred, tests/rounds and tests/metal are used as they are. What is other here, and nothing else:

 1. The server is the one of tests/metal/server.sh, not of tests/qemu/server.sh.
 2. The machine's port is opened with --from for the caller's one address, and the run ends before anything is crashed when virtax
    answers with another one.
 3. The hardware's watchdog runs before each crash and is stopped after it (tests/metal/watchdog.py).
 4. From one crash to the next 430 to 470 s pass, and 60 s to the first. The processor is drawn of 12.
 5. After each crash, with the time since the panic: what the kernel's log says of ccp, and each change of `raise status`. The rule
    of 240 s is asked of `raise status` and not of `raise loaded` alone.
 6. Then servermem.py takes 8 GiB of the second Linux's memory and looks at it for 300 s, also after the last crash. A wrong byte there,
    or a look that was not made, ends the row as a wrong page of the machine does.
 7. The control writes `off` into /etc/raise/grow before its first crash, in place of taking the second Linux out by hand, and takes the
    word away at its end.
 8. No crash is ordered after --last, none after the tenth in orders.txt beside this file, and none when the server's `raise` is not the
    one whose SHA-256 is in RAISE beside this file.
 9. What it fetches after a loss leaves out the packed folders of the worker, and the memory look (6) says how much of its 8 GiB can only
    be the dead Linux's: the second Linux itself has less than 3 GiB.
10. Before each crash a new mark has to be heard on the server's console. Until it is, nothing is crashed, for at most 15 minutes.
11. After each crash all of `raise status`, /run/raise/left.json, /run/raise/grow.json, the state of each device on the bus and the kernel's
    log are kept. A device that a Linux of the part kept off the bus may have no driver and no bus in any later Linux of it. When one has, the
    row ends: the yes of `raise status` would rest on something that nobody has shown.
12. From the second crash of the row on, three things more end it when they are not so: driver_override of the graphics unit 0000:07:00.0
    says off-until-the-restart; its driver amdgpu wrote no line about it into the kernel's log; and the USB controller 0000:07:00.4 has not
    died there."""
import argparse
import os
import re
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "tests/chain")]
import chain  # noqa: E402  (it puts tests/hundred, tests/rounds/next and tests/rounds on the path)
import elsewhere  # noqa: E402
import loop as hundred  # noqa: E402
from elsewhere import Incomplete, now, on, reach  # noqa: E402
from loop import YES, Loss, utc  # noqa: E402
import random  # noqa: E402
import secrets  # noqa: E402
import socket  # noqa: E402

METAL = HERE / "tests/metal"
elsewhere.SERVER = hundred.SERVER = METAL / "server.sh"
chain.tree = lambda: (HERE / "TREE").read_text().strip()
PAUSES, FIRST, PROCESSORS = (430, 470), 60, 12
PROTECTED, UNPROTECTED = 240, 300  # s after a panic: until it has to be protected, and in a control for so long it may not be
MEMORY, LOOKS_FOR = 8192, 300  # MiB, and s
GRAPHICS, USB, OVERRIDE = "0000:07:00.0", "0000:07:00.4", "off-until-the-restart"
KEPT_OFF = re.compile(r"card ([0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-9]) .*kept off the bus")
# Each device of the bus: its name, its number, whether it may write by itself (bit 2 of its command register), and its driver.
DEVICES = """for d in /sys/bus/pci/devices/*; do c=$(od -An -tu2 -j4 -N2 "$d/config" | tr -d ' ')
echo "${d##*/} $(cat "$d/vendor" "$d/device" | xargs) bus $(( (c >> 2) & 1 )) $(basename "$(readlink "$d/driver" || echo none)")"; done"""
WATCHDOG, MOST = 900, 10
ORDERS = HERE / "orders.txt"
OFF = "/etc/raise/grow"


def plan(seed, crashes):
    draw = random.Random(seed)
    return [(draw.randint(*PAUSES) if number else FIRST, draw.randrange(PROCESSORS)) for number in range(crashes)]


chain.plan = plan


# With the word off `raise grow` writes neither of its two files.
WHEN_THERE = "cd /run/raise && if [ -e {0} ]; then cat {0}; else echo '(this file is not there)'; fi"


class Real(chain.Row):
    def __init__(self, folder, args):
        super().__init__(folder, args)
        self.off = set()  # The devices that a Linux of this part kept off the bus.

    def make(self, worker):
        """As in tests/hundred/loop.py, and the port is for this caller alone."""
        source, name = on(self.desk, "cat python.disk").strip(), f"row-{secrets.token_hex(4)}"
        disk = self.vx("disk", "copy", source, "--name", name)["id"]
        self.made.append(("disk", "remove", disk))
        self.until("the machine's disk is ready", lambda: self.vx("disk", "get", disk)["ready"], 120)
        net = self.vx("network", "create", "--name", name)["id"]
        self.made.append(("network", "remove", net))
        words = ["python", "-I", "-c", (HERE / "tests/hundred/machine.py").read_text(), "/numbers", "8080", *(["plant"] if self.args.part == "plant" else [])]
        self.machine = self.vx("machine", "create", disk, "--name", name, "--cpus", "2", "--memory", "512M", "--net", f"eth0={net}", "--on", worker, "--", *words)["id"]
        self.made.append(("machine", "remove", self.machine))
        port = self.vx("port", "allocate", "ports", "tcp", "--to", f"{self.machine}:eth0:8080", "--from", f"{self.args.caller}/32")
        self.made.append(("port", "release", port["id"]))
        if port.get("from") != [f"{self.args.caller}/32"]:
            raise Incomplete("the port is open to others")
        at = (port["address"], int(port["port"]))
        self.until("the machine runs", lambda: self.on_worker(worker), 120)
        self.until("its port is open", lambda: socket.create_connection(at, 2).close() is None, 60)
        self.caller, self.listener = self.watched = [hundred.Caller(at, self.folder), hundred.Listener(at, self.folder)]
        for one in self.watched:
            one.start()
        self.until("the machine answers, speaks and has looked at its memory", lambda: min(one.own.looks for one in self.watched) > 1, 60)
        free = int(self.inside("python", "-I", "-c", "import os; its = os.statvfs('/numbers'); print(its.f_bavail * its.f_frsize >> 20)"))
        self.meta["machines_disk_free_mib"] = free
        if free < hundred.ROOM:
            raise Incomplete(f"the machine's disk has {free} MiB free, and its file can need {hundred.ROOM}")

    # ---- What is asked of the real server beside that.

    def watchdog(self, *words):
        return on(self.n, "python3 -I - " + " ".join(map(str, words)), 60, input=(METAL / "watchdog.py").read_text()).strip()

    def notes(self, name, text):
        with (self.folder / name).open("a") as file:
            file.write(text.rstrip("\n") + "\n")

    def ccp(self, number, panic):
        said = self.until("the kernel's log can be asked", lambda: on(self.n, "echo \"$(cut -d' ' -f1 /proc/uptime) s after this Linux woke\"; dmesg | grep -w ccp || echo '(no line)'", 30), 60)
        self.notes("ccp.txt", f"---- after crash {number}, {(now() - panic) / 1e9:.1f} s after the panic\n{said}")
        return "tee enabled" in said

    def statuses(self, number, panic, seconds):
        """Each change of what raise says, with its time after the panic. Ends when it says yes, or after so many seconds."""
        last = None
        while True:
            said = self.until("raise status can be asked", lambda: on(self.n, "raise status 2>&1; echo \"status $?\"", 30), 60)
            at, lines = (now() - panic) / 1e9, said.splitlines()
            shown = [one for one in lines if one.startswith(("protected against a crash", "NOT PROTECTED", "status "))]
            if shown != last:
                self.notes("status.txt", f"---- after crash {number}, {at:.1f} s after the panic, {utc()} UTC\n" + "\n".join(shown))
                last = shown
            yes = YES in lines and lines[-1] == "status 0"
            if yes or at > seconds:
                self.notes("status.txt", f"---- all of it, after crash {number}, {at:.1f} s after the panic\n{said}")
                return at if yes else None, [one for one in shown if one.startswith("NOT PROTECTED")]
            self.still()
            time.sleep(1)

    def memory(self, number, seconds, *plant):
        """Begins the look at the server's own memory. `looked_at` waits for its end."""
        path = self.folder / f"servermem-{number}.txt"
        program = (HERE / "servermem.py").open("rb")
        out = path.open("xb")
        self.look_at = path, subprocess.Popen(reach(self.n, f"nice -n 5 python3 -I - {MEMORY} {seconds} {' '.join(plant)}"), stdin=program, stdout=out, stderr=subprocess.STDOUT)

    def looked_at(self, seconds):
        path, program = self.look_at
        self.until("the look at the server's memory ends", lambda: program.poll() is not None, seconds)
        return program.returncode, path.read_text(errors="replace").splitlines()[-1:]

    def may(self, number):
        """Raises when this crash is one too many, too late, or of another build."""
        so_far = len(ORDERS.read_text().splitlines()) if ORDERS.exists() else 0
        wants, has = (HERE / "RAISE").read_text().strip(), on(self.n, "sha256sum < /usr/lib/raise/raise", 30).split()[0]
        for wrong, why in ((so_far >= MOST, f"{so_far} crashes were ordered already"), (time.time() > self.args.last, "the last hour is over"), (wants != has, "another build runs there")):
            if wrong:
                raise (Loss if self.crashed else Incomplete)(f"no crash {number}: {why}")

    def heard(self, number):
        """Waits until the console says what was just written to it. Without it a crash would show nothing."""
        end = time.monotonic() + 900
        while True:
            mark, begin = f"as-you-were heard {secrets.token_hex(16)}", self.ends(self.n)
            on(self.n, f"echo '<1>{mark}' > /dev/kmsg", 30)
            for _ in range(50):
                if mark.encode() in self.console(self.n, begin).replace(b"\0", b""):
                    return
                self.still()
                time.sleep(0.2)
            self.notes("console.txt", f"{utc()} UTC, before crash {number}: a mark was not heard within 10 s")
            if time.monotonic() > end:
                raise (Loss if self.crashed else Incomplete)(f"no crash {number}: the console is not heard")

    def keeps(self, name, n, command):
        if not name.endswith(".tar.gz"):
            super().keeps(name, n, command)

    def devices(self, number):
        """Keeps what the server says of its memory and its devices, and names each device that was kept off once and is not any more."""
        for name, command in (("raise-status", "raise status 2>&1; echo \"status $?\""), ("left.json", WHEN_THERE.format("left.json")), ("grow.json", WHEN_THERE.format("grow.json")),
                              ("devices", DEVICES), ("override", f"cat /sys/bus/pci/devices/{GRAPHICS}/driver_override"), ("kernel", "dmesg | grep -v '\\[UFW'")):
            said = self.until(f"the server says its {name}", lambda: on(self.n, command, 30), 60)
            (self.folder / f"after-{number}-{name}{'' if '.' in name else '.txt'}").write_text(said)
        rows = dict(line.split(" ", 1) for line in (self.folder / f"after-{number}-devices.txt").read_text().splitlines())
        back = [f"{card}: {rows[card]}" for card in sorted(self.off) if card in rows and not rows[card].endswith(" bus 0 none")]
        self.off |= set(KEPT_OFF.findall((self.folder / f"after-{number}-raise-status.txt").read_text()))
        if number > 1:
            override = (self.folder / f"after-{number}-override.txt").read_text().strip()
            kernel = (self.folder / f"after-{number}-kernel.txt").read_text().splitlines()
            if override != OVERRIDE:
                back.append(f"driver_override of {GRAPHICS} says {override!r}")
            back += [f"the driver of the graphics unit wrote: {line.strip()}" for line in kernel if f"amdgpu {GRAPHICS}" in line][:1]
            back += [f"the USB controller died: {line.strip()}" for line in kernel if USB in line and "HC died" in line][:1]
        return back

    # ---- One crash.

    def round(self, number, due, drawn):
        began, control = now(), self.args.part == "control"
        last_of_control = control and number == self.args.rounds
        if last_of_control:
            if on(self.n, "cat /sys/kernel/kexec_crash_loaded").strip() != "0":
                raise Loss("a second Linux waits in the control, so it is no control")
            on(self.n, "sysctl -qw kernel.panic=10")
        elif not self.protected(self.n):
            raise (Loss if self.crashed else Incomplete)(f"the server is not protected before crash {number}")
        if control and number == 1:
            on(self.n, f"install -d /etc/raise && echo off > {OFF} && sync {OFF} /etc/raise")
        has = int(on(self.n, "nproc"))
        processor = drawn % has
        while now() < due:
            self.still()
            time.sleep(0.05)
        self.may(number)
        if self.args.part in ("try", "plant"):
            return self.without_a_crash()
        self.heard(number)
        self.notes("watchdog.txt", f"before crash {number}: {self.watchdog('restart', WATCHDOG)}")  # Without one it ends here, and nothing is crashed.
        late, before, load = (now() - due) / 1e9, self.caller.own.count, os.getloadavg()
        with ORDERS.open("a") as file:
            file.write(f"{time.strftime('%FT%TZ', time.gmtime())} crash {number} of {self.args.rounds}, {self.args.part}, on processor {processor} of {has}\n")
        os.sync()
        self.args.what = "control" if last_of_control else "run"
        panic, silent, quiet, goes_on, took = self.falls(self.n, processor)
        self.notes("watchdog.txt", f"after crash {number}: {self.until('the watchdog can be stopped', lambda: self.watchdog('off'), 120)}")

        def step(name):
            took[name] = round((now() - panic) / 1e6)
        tee = self.ccp(number, panic)
        if control:  # Its first crash. For so long the server may not say yes.
            at, reasons = self.statuses(number, panic, UNPROTECTED)
            if at is not None:
                raise Loss(f"with the word off the server was protected again after {at:.0f} s, so the control is none")
        else:
            at, reasons = self.statuses(number, panic, PROTECTED)
            if at is None:
                raise Loss(f"the server is not protected {PROTECTED} s after crash {number}: {'; '.join(reasons)}")
            took["protected"] = round(at * 1000)
        words, there, up = self.loaded()
        worker = self.facts["A"]["worker"]
        self.until("the server's worker runs again", lambda: self.health(worker) == "alive", 120)
        self.until("the cluster has the machine there", lambda: self.on_worker(worker), 60)
        step("in_cluster")
        its, wrong, away = self.look(number)
        step("whole")
        tee = self.ccp(number, panic) or tee
        found, back = None, []
        if not control:
            self.memory(number, LOOKS_FOR)
            code, found = self.looked_at(LOOKS_FOR + 120)
            if code:
                raise Loss(f"the server's own memory after crash {number}: {' '.join(found) or code}")
            if back := self.devices(number):  # After the look, so that a driver that comes late is seen too.
                raise Loss(f"after crash {number} the devices are not as they have to be: {'; '.join(back)}")
        else:
            self.devices(number)
        self.looked()
        self.held(number, "A", "after its comeback")
        row = dict(crash=number, processor=processor, of=has, panic_utc=utc(panic), late_s=round(late, 1), silent_ms=silent, listener_silent_ms=quiet, goes_on_ms=goes_on,
                   tee_enabled=tee, reasons=reasons, loaded=there, after_panic_ms=took, processors=its["processors"], memory_kb=its["total_kb"],
                   away_mib=None if away is None else round(away, 1), left=(its["grown"] or {}).get("left"), wrong=wrong, server_memory=found, kept_off=sorted(self.off), ways=its["ways"],
                   lines=[before, self.caller.own.count], said=self.listener.own.count, up_s=self.caller.own.up, looks=self.caller.own.looks,
                   connections=[one.port for one in self.watched], whole_s=round((now() - began) / 1e9, 1), load=[round(one, 2) for one in load])
        self.rounds.append(row)
        self.save("rounds.jsonl", row)
        text = (f"{number:3}  panic {row['panic_utc']} on processor {processor} of {has}, silent {silent:,} and {quiet:,} ms, tee enabled: {'yes' if tee else 'NO'}, "
                + (f"protected again after {at:.1f} s" if at else f"not protected for {UNPROTECTED} s, as it has to be") + f", {its['processors']} processors, {its['total_kb'] >> 10:,} MiB, "
                f"lines to {row['lines'][1]:,} and {row['said']:,}" + (f", {found[0]}" if found else "") + (f". NOT WHOLE: {'; '.join(wrong)}" if wrong and not control else ""))
        print(text, flush=True)
        self.notes("rounds.txt", text)
        for one in self.watched:
            one.forget(panic)
        return panic

    def without_a_crash(self):
        """All that a crash needs, and what is asked after it."""
        if self.args.part == "plant":
            self.until("the machine finds its changed byte", lambda: False, 60)
        self.notes("watchdog.txt", f"set: {self.watchdog('restart', WATCHDOG)}\nstopped: {self.watchdog('off')}")
        since = now()
        self.ccp(0, since)
        self.statuses(0, since, PROTECTED)
        self.memory("clean", 20)
        clean = self.looked_at(180)
        self.memory("planted", 20, "plant")
        planted = self.looked_at(180)
        print(f"the server's memory: {clean}; with a byte changed: {planted}", flush=True)
        if clean[0] != 0 or planted[0] != 1:
            raise Incomplete("the look at the server's memory does not see what it has to see")
        return since

    def from_its_disk(self):
        """After the control: the server starts by itself, and its watchdog is stopped."""
        self.watched = []
        self.notes("watchdog.txt", f"after the control: {self.until('the server starts by itself', lambda: self.watchdog('off'), 900)}")
        super().from_its_disk()

    def end(self, lost):
        if self.args.part == "control":
            self.args.what = "control"  # So its end is that of a control, also when it broke off before its second crash.
        try:
            return super().end(lost)
        finally:
            if self.args.part == "control":
                self.watched = []
                self.notes("word.txt", self.until("the word is taken away", lambda: on(self.n, f"rm -f {OFF}; sync; test ! -e {OFF} && echo 'the word off is taken away'", 30), 300))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("part", choices=("plan", "try", "plant", "row", "control"))
    p.add_argument("folder", type=Path, nargs="?")
    p.add_argument("--server", default="2")
    p.add_argument("--caller")
    p.add_argument("--last", type=int, default=0)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--crashes", type=int, default=2, dest="rounds")
    args = p.parse_args()
    if args.part == "plan":
        print("\n".join(f"{number:3}  pause {pause} s, processor {processor} of 12" for number, (pause, processor) in enumerate(plan(args.seed, args.rounds), 1)))
        return 0
    if not (args.folder and args.caller and 0 < args.last <= 1798570800) or not 1 <= args.rounds <= 8:  # 29 December 2026, 19:00 UTC
        p.error("a folder, the caller's address, the last second, and at most 8 crashes in a part")
    elsewhere.caller(args.caller)
    if args.part == "control":
        args.rounds = 2
    if args.part in ("try", "plant"):
        args.rounds = 1
    args.what, args.without = "run", "second"
    args.servers, args.desk = [args.server], args.server
    os.umask(0o077)
    hundred.Loop = Real
    return hundred.run(args.folder, args)


if __name__ == "__main__":
    sys.exit(main())
