#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Crash after crash of one REAL server with no restart in between, under load: tests/chain/chain.py, on a rented server.

  real.py try <new folder> ...       everything but a crash, and the look at the server's memory with one byte changed on purpose
  real.py plant <new folder> ...     no crash either: the machine changes one byte of its own memory, and its look has to find it
  real.py row <new folder> --server 2 --caller <address> --last <seconds since 1970> --beacon <folder> --crashes <n>
  real.py plain <new folder> ...     one crash with virtax alone, without any part of mine. Both machines have to lose their connections

tests/chain, tests/hundred, tests/rounds and tests/metal are used as they are. What is other here, and nothing else:

 1. The server is the one of tests/metal/server.sh, not of tests/qemu/server.sh.
 2. Each port is opened with --from for the caller's one address. When virtax answers with another one the port is released at once,
    and the run ends before anything is crashed.
 3. The hardware's watchdog runs before each crash and is stopped after it (tests/metal/watchdog.py).
 4. The moment and the processor of each crash come from a round of the public beacon that is named when the crash before is read
    (tests/chain/beacon.py). The processor is drawn of 12 and not of 4, and is taken from as many as the server has then. A round of
    which the beacon does not say before its time that it is not there yet is not used, and another one is named (unused-draws.jsonl).
 5. After each crash, with the time since the panic: what the kernel's log says of ccp, and each change of `raise status`. The rule
    of 240 s is asked of `raise status` and not of `raise loaded` alone.
 6. Then servermem.py takes 8 GiB of the second Linux's memory and looks at it for 60 s, after each tenth crash and the last one for
    300 s. A wrong byte there, or a look that was not made, ends the row as a wrong page of the machine does.
 7. A second machine works beside the asked one (loads.py write). One number after the other goes to it over one connection, and it
    confirms each when it is on its disk. Its connection has to live through all crashes too, and after each one it has to confirm more.
 8. A server that is not whole after a crash ends the row (tests/rounds/next/whole.py). In chain.py it is only told.
 9. No crash is ordered after --last, none after so many in orders.txt beside this file (MOST), and none when the server's `raise` is
    not the one whose SHA-256 is in RAISE beside this file. For `plain` there may be no `raise` at all.
10. What it fetches after a loss leaves out the packed folders of the worker. The look (6) says how much of its 8 GiB can only be the
    dead Linux's: the second Linux itself has less than 3 GiB.
11. Before each crash a new mark has to be heard on the server's console. Until it is, nothing is crashed, for at most 15 minutes.
12. After each crash all of `raise status`, /run/raise/left.json, /run/raise/grow.json, the state of each device on the bus and the
    kernel's log are kept, and out of that log the lines of the network card with their times (after-<n>-card.txt). A device that a
    Linux of the part kept off the bus may have no driver and no bus in any later Linux of it. When one has, the row ends.
13. From the second crash of the row on, three things more end it when they are not so: driver_override of the graphics unit
    0000:07:00.0 says off-until-the-restart; its driver amdgpu wrote no line about it into the kernel's log; and the USB controller
    0000:07:00.4 has not died there.
14. The caller reaches the server over the internet. An order that failed because its login did (ssh ends with 255) is given again, at most
    twice more, and each time is written into said.txt. That is not so for the order that crashes, and not for one that makes, starts, stops
    or takes away something. A step that waits for something asks again by itself, and nothing is changed there.
15. The files of the packets have only those between the two servers. The caller has a public address, and strangers try each port of such
    an address. tests/rounds/packets.py takes every packet of the port, and count.py then finds more than one connection."""
import argparse
import functools
import os
import re
from pathlib import Path
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE / "tests/chain")]
import chain  # noqa: E402  (it puts tests/hundred, tests/rounds/next and tests/rounds on the path)
import beacon  # noqa: E402
import elsewhere  # noqa: E402
import loop as hundred  # noqa: E402
from elsewhere import Incomplete, now, part, reach  # noqa: E402
from loop import YES, Loss, utc  # noqa: E402
import json  # noqa: E402
import secrets  # noqa: E402
import socket  # noqa: E402
import struct  # noqa: E402
import packets  # noqa: E402

METAL = HERE / "tests/metal"
elsewhere.SERVER = hundred.SERVER = METAL / "server.sh"
chain.tree = lambda: (HERE / "TREE").read_text().strip()
beacon.PROCESSORS = 12
PROTECTED = 240  # s after a panic until it has to be protected
MEMORY, LOOKS_FOR, LONGER = 8192, 60, 300  # MiB, and s: after a crash, and after each tenth and the last
LOADED = "512M"  # The memory of the machine with the load
GRAPHICS, USB, OVERRIDE = "0000:07:00.0", "0000:07:00.4", "off-until-the-restart"
KEPT_OFF = re.compile(r"card ([0-9a-f]{4}:[0-9a-f]{2}:[0-9a-f]{2}\.[0-9]) .*kept off the bus")
# Each device of the bus: its name, its number, whether it may write by itself (bit 2 of its command register), and its driver.
DEVICES = """for d in /sys/bus/pci/devices/*; do c=$(od -An -tu2 -j4 -N2 "$d/config" | tr -d ' ')
echo "${d##*/} $(cat "$d/vendor" "$d/device" | xargs) bus $(( (c >> 2) & 1 )) $(basename "$(readlink "$d/driver" || echo none)")"; done"""
WATCHDOG, MOST = 900, dict(row=100, plain=3)
ORDERS = HERE / "orders.txt"
LAST = 1798660800  # 30 December 2026, 20:00 UTC
ONCE = re.compile(r"sysrq-trigger|insmod|^vx '?(?:machine|disk|network|port)'? '?(?:create|copy|allocate|start|stop|remove|release)")
CARD = re.compile(r" ice\b|0000:01:00\.[01]|enp1s0f[01]np[01]")


WHEN_THERE = "cd /run/raise && if [ -e {0} ]; then cat {0}; else echo '(this file is not there)'; fi"


def between(peer, ports):
    """The rules of packets.only for Linux, and one more: the packet comes from this other address or goes to it."""
    ask = []
    for at in (0, 2):  # where it comes from, and where it goes
        ask.append((0x48, None, None, at))
        ask += [(0x15, "take", None, port) for port in ports]
    rules = [(0x28, None, None, 0xFFFFF000), (0x15, None, "leave", 0x800), (0x30, None, None, 9), (0x15, None, "leave", 6), (0x28, None, None, 6), (0x45, "leave", None, 0x1FFF),
             (0x20, None, None, 12), (0x15, "ports", None, peer), (0x20, None, None, 16), (0x15, None, "leave", peer), (0xB1, None, None, 0), *ask, (6, None, None, 0), (6, None, None, packets.LONGEST)]
    places = dict(leave=len(rules) - 2, take=len(rules) - 1, ports=10)
    return b"".join(struct.pack("HBBI", code, *(places[to] - n if to else 0 for to in (yes, no)), value) for n, (code, yes, no, value) in enumerate(rules, 1))


WAITS = [0]  # In how many steps that wait and ask again by themselves this program is right now.


def on(server, command, seconds=60, once=elsewhere.on, **more):
    for left in (2, 1, 0):
        try:
            return once(server, command, seconds, **more)
        except RuntimeError as error:
            if WAITS[0] or not left or ONCE.search(command) or " on a server: exit 255: " not in str(error):
                raise
            print(f"{utc()} UTC, a login failed, and its order is given again: {command.split()[0]}", flush=True)
            time.sleep(1)


for module in (chain, elsewhere, hundred):
    module.on = on


class Real(chain.Row):
    def __init__(self, folder, args):
        super().__init__(folder, args)
        self.off = set()  # The devices that a Linux of this part kept off the bus.
        self.asks, self.load, self.loaded_machine = None, None, None

    def until(self, *words):
        WAITS[0] += 1
        try:
            return super().until(*words)
        finally:
            WAITS[0] -= 1

    def make_asked(self, worker):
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
        at = self.port(self.machine)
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

    def port(self, machine):
        """A port for this caller alone. One that is open to others may not stay for a second, and after a loss all that was made stays as it is."""
        port = self.vx("port", "allocate", "ports", "tcp", "--to", f"{machine}:eth0:8080", "--from", f"{self.args.caller}/32")
        self.made.append(("port", "release", port["id"]))
        if port.get("from") != [f"{self.args.caller}/32"]:
            try:
                self.undo(*self.made[-1])
            except (RuntimeError, subprocess.SubprocessError) as error:
                raise Incomplete(f"THE PORT {port['id']} IS STILL OPEN TO OTHERS, release it by hand: {error}") from error
            self.made.pop()
            raise Incomplete("the port was open to others, and it is released")
        packets.only = functools.partial(between, int.from_bytes(socket.inet_aton(socket.gethostbyname(port["address"])), "big"))
        return port["address"], int(port["port"])

    # ---- The machine with the load.

    def make_loaded(self, worker):
        """Beside the asked machine: it writes to its disk all the time, and confirms one number after the other (loads.py)."""
        source, name = on(self.desk, "cat python.disk").strip(), f"load-{secrets.token_hex(4)}"
        disk = self.vx("disk", "copy", source, "--name", name)["id"]
        self.made.append(("disk", "remove", disk))
        self.until("the loaded machine's disk is ready", lambda: self.vx("disk", "get", disk)["ready"], 120)
        net = self.vx("network", "create", "--name", name)["id"]
        self.made.append(("network", "remove", net))
        program = (HERE / "loads.py").read_text()
        self.loaded_machine = self.vx("machine", "create", disk, "--name", name, "--cpus", "2", "--memory", LOADED, "--net", f"eth0={net}", "--on", worker, "--",
                                      "python", "-I", "-c", program, "write")["id"]
        self.made.append(("machine", "remove", self.loaded_machine))
        host, port = self.port(self.loaded_machine)
        self.load = self.folder / "load"
        self.load.mkdir()
        with (self.load / "said.txt").open("w") as said:
            # Its program takes one connection and no second one. So nothing knocks before the real caller does, and it is begun again only when it had none.
            end = time.monotonic() + 60
            while True:
                self.asks = subprocess.Popen([sys.executable, "-I", str(HERE / "loads.py"), "ask", str(self.load), f"{host}:{port}"], stdout=said, stderr=subprocess.STDOUT)
                time.sleep(3)
                if self.asks.poll() is None and self.confirmed()[0] > 0:
                    break
                if self.confirmed()[0] or time.monotonic() > end:
                    raise Incomplete("the loaded machine does not answer")
                if self.asks.poll() is None:
                    self.asks.kill()
                self.asks.wait()
        self.meta["loaded_machine"] = self.loaded_machine

    def undo(self, kind, word, which):
        """The one that it is under waits for the asked machine to stop. Here each machine is waited for by its own name."""
        asked = self.machine
        if kind == "machine":
            self.machine = which
        try:
            super().undo(kind, word, which)
        finally:
            self.machine = asked

    def confirmed(self):
        """How many numbers the loaded machine has confirmed, and how many MiB it has written beside them."""
        try:
            last = json.loads((self.load / "rows.jsonl").read_text().splitlines()[-1])
        except (OSError, IndexError, ValueError):
            return 0, 0
        return last["confirmed"], last["mib"]

    def loaded_works(self, since, what):
        """The one connection to the loaded machine is still there, and new numbers are confirmed and new blocks written on it."""
        def more():
            if self.asks.poll() is not None or (self.load / "ask.json").exists():
                raise Loss(f"the connection to the loaded machine ended {what}: {self.word_of_the_load()}")
            now_ = self.confirmed()
            return now_[0] >= since[0] + 20 and now_[1] > since[1]
        self.until(f"the loaded machine confirms and writes more {what}", more, 60)

    def word_of_the_load(self):
        try:
            return (self.load / "ask.json").read_text()[:300]
        except OSError:
            return "it wrote nothing"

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
        its = self.args.part
        so_far = sum(f", {its}, " in line for line in ORDERS.read_text().splitlines()) if ORDERS.exists() else 0
        if its == "plain":
            other = on(self.n, "ls -d /usr/lib/raise /var/lib/raise /run/raise 2> /dev/null; cat /sys/kernel/kexec_crash_loaded", 30).split() != ["0"]
        else:
            other = on(self.n, "sha256sum < /usr/lib/raise/raise", 30).split()[0] != (HERE / "RAISE").read_text().strip()
        for wrong, why in ((so_far >= MOST.get(its, 1), f"{so_far} crashes were ordered already"), (time.time() > self.args.last, "the last hour is over"), (other, "another build runs there")):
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
        asked = [("raise-status", "raise status 2>&1; echo \"status $?\""), ("left.json", WHEN_THERE.format("left.json")), ("grow.json", WHEN_THERE.format("grow.json")),
                 ("devices", DEVICES), ("kernel", "dmesg | grep -v '\\[UFW'")]
        if GRAPHICS:  # A virtual server, where this is practised, has none.
            asked.insert(4, ("override", f"cat /sys/bus/pci/devices/{GRAPHICS}/driver_override"))
        for name, command in asked:
            said = self.until(f"the server says its {name}", lambda: on(self.n, command, 30), 60)
            (self.folder / f"after-{number}-{name}{'' if '.' in name else '.txt'}").write_text(said)
        self.card(number)
        rows = dict(line.split(" ", 1) for line in (self.folder / f"after-{number}-devices.txt").read_text().splitlines())
        back = [f"{card}: {rows[card]}" for card in sorted(self.off) if card in rows and not rows[card].endswith(" bus 0 none")]
        self.off |= set(KEPT_OFF.findall((self.folder / f"after-{number}-raise-status.txt").read_text()))
        if number > 1 and GRAPHICS:
            override = (self.folder / f"after-{number}-override.txt").read_text().strip()
            kernel = (self.folder / f"after-{number}-kernel.txt").read_text().splitlines()
            if override != OVERRIDE:
                back.append(f"driver_override of {GRAPHICS} says {override!r}")
            back += [f"the driver of the graphics unit wrote: {line.strip()}" for line in kernel if f"amdgpu {GRAPHICS}" in line][:1]
            back += [f"the USB controller died: {line.strip()}" for line in kernel if USB in line and "HC died" in line][:1]
        return back

    def moment(self, number, before):
        """As in chain.py. A round of which the beacon does not say beforehand that it is not there yet is not used: another one is named, before anything is crashed."""
        for tried in range(20):
            at, its = beacon.draw(self.args.beacon, number, self.still)
            if its["before"] == beacon.TOO_EARLY:
                self.save("draws.jsonl", its)
                return now() + round((at - time.time()) * 1e9), its["processor"]
            self.save("unused-draws.jsonl", its)
            for one in ("asks", "came"):
                (self.args.beacon / f"{number}.{one}").rename(self.args.beacon / f"{number}-unused-{tried}.{one}.kept")
        raise (Loss if self.crashed else Incomplete)(f"no crash {number}: the beacon does not say that a round is not there yet")

    # ---- One crash.

    def round(self, number, due, drawn):
        began, plain = now(), self.args.part == "plain"
        if plain:
            on(self.n, "sysctl -qw kernel.panic=10")  # So that the server starts again by itself, as in results/rented-controls-2.
        elif not self.protected(self.n):
            raise (Loss if self.crashed else Incomplete)(f"the server is not protected before crash {number}")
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
        self.loaded_works(self.confirmed(), f"before crash {number}")
        late, before, load = (now() - due) / 1e9, self.caller.own.count, os.getloadavg()
        written = self.confirmed()
        with ORDERS.open("a") as file:
            file.write(f"{time.strftime('%FT%TZ', time.gmtime())} crash {number} of {self.args.rounds}, {self.args.part}, on processor {processor} of {has}\n")
        os.sync()
        self.args.what = "control" if plain else "run"
        panic, silent, quiet, goes_on, took = self.falls(self.n, processor)
        self.notes("watchdog.txt", f"after crash {number}: {self.until('the watchdog can be stopped', lambda: self.watchdog('off'), 120)}")

        def step(name):
            took[name] = round((now() - panic) / 1e6)
        self.loaded_works(self.confirmed(), f"after crash {number}")
        step("load_goes_on")
        tee = self.ccp(number, panic)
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
        looks_for = LONGER if number % 10 == 0 or number == self.args.rounds else LOOKS_FOR
        for tried in ("", "-again", "-again-2"):
            self.memory(f"{number}{tried}", looks_for)
            code, found = self.looked_at(looks_for + 120)
            if code != 255:
                break
            print(f"{utc()} UTC, the login of the look at the server's memory failed after crash {number}", flush=True)
        if code:
            raise Loss(f"the server's own memory after crash {number}: {' '.join(found) or code}")
        back = self.devices(number)  # After the look, so that a driver that comes late is seen too.
        if back:
            raise Loss(f"after crash {number} the devices are not as they have to be: {'; '.join(back)}")
        self.looked()
        self.held(number, "A", "after its comeback")
        self.loaded_works(written, f"since crash {number}")
        confirmed = self.confirmed()
        row = dict(crash=number, processor=processor, of=has, panic_utc=utc(panic), late_s=round(late, 1), silent_ms=silent, listener_silent_ms=quiet, goes_on_ms=goes_on,
                   tee_enabled=tee, reasons=reasons, loaded=there, after_panic_ms=took, processors=its["processors"], memory_kb=its["total_kb"],
                   away_mib=None if away is None else round(away, 1), left=(its["grown"] or {}).get("left"), wrong=wrong, server_memory=found, looked_s=looks_for, kept_off=sorted(self.off), ways=its["ways"],
                   lines=[before, self.caller.own.count], said=self.listener.own.count, up_s=self.caller.own.up, looks=self.caller.own.looks, load_confirmed=[written[0], confirmed[0]], load_mib=[written[1], confirmed[1]],
                   connections=[one.port for one in self.watched], whole_s=round((now() - began) / 1e9, 1), load=[round(one, 2) for one in load])
        self.rounds.append(row)
        self.save("rounds.jsonl", row)
        text = (f"{number:3}  panic {row['panic_utc']} on processor {processor} of {has}, silent {silent:,} and {quiet:,} ms, tee enabled: {'yes' if tee else 'NO'}, protected again after {at:.1f} s, "
                f"{its['processors']} processors, {its['total_kb'] >> 10:,} MiB, {'nobody knows how much' if away is None else f'{away:,.0f} MiB'} stays away, lines to {row['lines'][1]:,} and {row['said']:,}, "
                f"{confirmed[0]:,} numbers and {confirmed[1]:,} MiB of the load" + (f", {found[0]}" if found else "") + (f". NOT WHOLE: {'; '.join(wrong)}" if wrong else ""))
        print(text, flush=True)
        self.notes("rounds.txt", text)
        for one in self.watched:
            one.forget(panic)
        if wrong:  # Written down first, so that the crash that ends the row has its line too. It is no round that was held.
            self.rounds.pop()
            raise Loss(f"the server is not whole after crash {number}: {'; '.join(wrong)}")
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

    def card(self, number):
        """Out of the kernel's log that was kept: each line of the network card's driver, with its time, for both ports."""
        lines = (self.folder / f"after-{number}-kernel.txt").read_text().splitlines()
        (self.folder / f"after-{number}-card.txt").write_text("".join(line + "\n" for line in lines if CARD.search(line)) or "(no line)\n")

    def make(self, worker):
        self.make_asked(worker)
        if self.args.part != "plant":
            self.make_loaded(worker)

    def run(self):
        if self.args.part != "plain":
            return super().run()
        # The server has virtax alone, so nothing is asked of any part of mine.
        self.consoles["A"], self.facts["A"] = self.ends(self.n), part(self.n, "facts")
        if self.facts["A"]["second"] == "1" or self.facts["A"]["keeps"]:
            raise Incomplete("the server has a part of mine, so it is no server with virtax alone")
        if "raise." in on(self.n, "cat /proc/cmdline", 30):
            raise Incomplete("the server runs in a second Linux")
        self.meta.update(utc=time.strftime("%FT%TZ", time.gmtime()), what="plain", beacon=beacon.URL, crashes_asked=1, server=self.facts["A"], tree=chain.tree(), load_before=os.getloadavg())
        self.make(self.facts["A"]["worker"])
        self.meta.update(machine=self.machine, start=self.caller.own.who, connections=[one.port for one in self.watched])
        self.round(1, *self.moment(1, now()))

    def from_its_disk(self):
        """After a crash with virtax alone: the server starts by itself, its watchdog is stopped, and the machine starts anew, so that its file can be read."""
        self.watched = []
        self.notes("watchdog.txt", f"after the crash: {self.until('the server starts by itself', lambda: self.watchdog('off'), 900)}")
        self.until("virtax runs again", lambda: self.health(self.facts["A"]["worker"]) == "alive", 300)
        if self.until("virtax says what the machine does", lambda: self.get()["phase"], 60) == "stopped":
            self.vx("machine", "start", self.machine)
        self.until("the machine runs", lambda: self.on_worker(self.facts["A"]["worker"]), 180)
        self.meta["boot_after"] = self.until("it can be asked", lambda: self.inside("cat", "/proc/sys/kernel/random/boot_id"), 120).decode().strip()

    def end(self, lost):
        if self.args.part == "plain":
            self.args.what = "control"  # So its end is that of a control, also when it broke off before its crash.
        if self.asks:
            try:
                self.stop_the_load(lost)
            except Loss as error:  # Only the end shows it. All that is fetched after a loss is fetched, and real.sh says NOT HELD.
                lost = f"LOST at the end, at {utc()} UTC: {error}"
                (self.folder / "stopped.txt").write_text(lost + "\n")
                print(lost, flush=True)
        return super().end(lost)

    def stop_the_load(self, lost):
        """The last question to the loaded machine: it reads all that it confirmed again, from its disk. A connection that ended has said so already."""
        (self.load / "stop").touch()
        try:
            self.asks.wait(300)
        except subprocess.TimeoutExpired:
            self.asks.kill()
            self.asks.wait()
        word, code = "the program that asks the loaded machine wrote nothing", 2
        if (self.load / "ask.json").exists():
            said = json.loads((self.load / "ask.json").read_text())
            code, word = whole_load(said)
        (self.load / "word.txt").write_text(word + "\n")
        print(f"the load: {word}", flush=True)
        if self.args.part == "plain":
            if code != 1:
                self.left(f"with virtax alone the connection to the loaded machine had to end: {word}")
        elif code and not lost:
            self.left(f"the load: {word}")
            raise Loss(f"the load: {word}")


def whole_load(said):
    """What became of the loaded machine: 0 all is there, 1 something is lost, 2 it cannot be said."""
    if said["end"] != "whole":
        return 1, f"LOST the connection ended after {said['confirmed']:,} confirmed numbers: {said['end']}"
    if said["processes"] != 1:
        return 1, f"LOST {said['processes']} programs answered over the one connection"
    if said["wrong"] or not said["confirmed"] == said["written"] == said["rows"]:
        return 1, f"LOST {said['confirmed']:,} numbers were confirmed, {said['rows']:,} are on the disk, {said['wrong']:,} of them wrong"
    if said["direct"] != 1:
        return 2, "NOT KNOWN the numbers were not read again from the disk itself"
    return 0, f"HELD {said['confirmed']:,} numbers confirmed over one connection by one start of the program, all on the disk and none wrong, beside {said['mib']:,} MiB written"


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("part", choices=("try", "plant", "row", "plain"))
    p.add_argument("folder", type=Path)
    p.add_argument("--server", default="2")
    p.add_argument("--caller", required=True)
    p.add_argument("--last", type=int, required=True)
    p.add_argument("--beacon", type=Path, required=True)
    p.add_argument("--crashes", type=int, default=1, dest="rounds")
    args = p.parse_args()
    if not 0 < args.last <= LAST or not 1 <= args.rounds <= MOST["row"]:
        p.error(f"the last second is {LAST} at most, and {MOST['row']} crashes are the most")
    elsewhere.caller(args.caller)
    if args.part != "row":
        args.rounds = 1
    args.what, args.without, args.seed, args.hours = "run", "second", None, None
    args.servers, args.desk = [args.server], args.server
    os.umask(0o077)
    hundred.Loop = Real
    return hundred.run(args.folder, args)


if __name__ == "__main__":
    sys.exit(main())
