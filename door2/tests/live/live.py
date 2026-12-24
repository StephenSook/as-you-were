# SPDX-License-Identifier: Apache-2.0
"""One trial: a strict machine is saved on two neighbours, its server is gone, and one of the two goes on with it.

  live.py <kind> <source> <neighbour> <third>     numbers of servers that run.sh has prepared
  live.py third                                   on the third server: the memory that it gives

Kinds: take-over, off, alone, changed, early. The programs behind it are described in src/main.rs. This one stands
between them: it carries the bytes, it takes the source away, it calls the machine, and it writes down what it saw.
"""
import ctypes
import json
import os
from pathlib import Path
import re
import shlex
import socket
import struct
import subprocess
import sys
import threading
import time
import hashlib

PORT = 7000
MIB = 128
AT = "/opt/door"
SAID = re.compile(r"(\S+) start=([0-9a-f]{16}) count=(\d+) up=(\d+)\.(\d{3})")


def evidence(events, source, neighbour):
    """What the events have to show. Raises ValueError with the reason if they do not."""
    saved = opened = taken = refused = None
    count = up = 0
    start = None
    after = 0
    for tag, *data in events:
        if tag == "save":
            owner, number, digest = data
            if owner != (3 if taken else 2) or (saved and number <= saved[1]) or len(digest) != 32:
                raise ValueError("a save of the wrong owner or instant")
            saved = data
        elif tag == "open":
            if not saved or data != saved[:2]:
                raise ValueError("opened for something that is not saved")
            opened = data
        elif tag == "answer":
            server, who, number, clock = data
            if not opened or opened != saved[:2]:
                raise ValueError("an answer before its save")
            if server != (neighbour if taken else source):
                raise ValueError("an answer from the wrong server")
            if number != count + 1 or clock < up or start not in (None, who):
                raise ValueError("not the machine that was there before")
            start, count, up = who, number, clock
            after += bool(taken)
        elif tag == "recovered":
            owner, number, digest = data
            if taken or owner != 3 or not saved or [number, digest] != saved[1:] or not count:
                raise ValueError("recovered something else than the last save")
            taken, opened = data, None
        elif tag == "refused":
            if not taken:
                raise ValueError("the old server refused before another one won")
            refused = True
        else:
            raise ValueError(tag)
    if after < 2 or not refused:
        raise ValueError("no answers after the takeover, or the old server was not refused")


def exact(stream, size):
    data = stream.read(size)
    if len(data) != size:
        raise EOFError(f"short read {len(data)} of {size}")
    return data


def copy(source, target, size):
    copied = bytearray()
    while len(copied) < size:
        chunk = exact(source, min(size - len(copied), 1 << 20))
        target.write(chunk)
        copied += chunk
    target.flush()
    return copied


def third():
    src, dst = sys.stdin.buffer, sys.stdout.buffer
    votes, saves = struct.unpack("<QQ", exact(src, 16))
    if not 0 < votes <= 65536 or not 0 < saves <= 1 << 30:
        raise ValueError("region size")
    regions = {2: bytearray(votes), 4: bytearray(saves)}
    while op := src.read(1):
        slot, off, size = struct.unpack("<QQQ", exact(src, 24))
        if not 0 < size <= len(regions[slot]) - off:
            raise ValueError("range")
        view = memoryview(regions[slot])[off:off+size]
        if op == b"W":
            view[:] = exact(src, size)
        elif op == b"R":
            dst.write(view)
            dst.flush()
        else:
            raise ValueError("operation")


def server(*words, **how):
    return subprocess.run(["bash", "tests/qemu/server.sh", *map(str, words)], check=True, capture_output=True,
                          text=True, timeout=60, **how).stdout


def on(n, command):
    return server("ssh", n, command).strip()


def only_of(wire, address):
    """Without it the saves on their way through the same network fill the socket, and it drops the machine's frames."""
    machine, = struct.unpack("!I", socket.inet_aton(address))
    # Take the frame if the IPv4 packet in it is from the machine or to it, and leave it otherwise.
    program = [(0x20, 0, 0, 26), (0x15, 2, 0, machine), (0x20, 0, 0, 30), (0x15, 0, 1, machine),
               (0x06, 0, 0, 0xffffffff), (0x06, 0, 0, 0)]
    code = ctypes.create_string_buffer(b"".join(struct.pack("HBBI", *line) for line in program))
    wire.setsockopt(socket.SOL_SOCKET, 26, struct.pack("HL", len(program), ctypes.addressof(code)))


class Trial:
    def __init__(self, kind, source, neighbour, other):
        self.kind, self.source, self.neighbour, self.other = kind, source, neighbour, other
        net = os.environ["AYW_NET"]
        self.host = f"192.168.{net}.200"
        self.qmp_at = Path(os.environ["AYW_STATE"]) / f"ayw{net}-{source}" / "qmp"
        self.events, self.procs = [], []
        self.taken = False
        # The last save whose gate was opened, and the answers on the wire with the cards that they came from.
        self.opened, self.answers = b"", {}
        # What was sent to the machine since the takeover, with the card that it was sent to.
        self.asked = []
        card = "ip -j address | python3 -c 'import json,sys; print(*[c[\"address\"] for c in json.load(sys.stdin) " \
               "for a in c[\"addr_info\"] if a.get(\"local\",\"\").startswith(\"192.168." + net + ".\")])'"
        self.cards = {on(n, card): n for n in (source, neighbour)}
        if len(self.cards) != 2:
            raise ValueError("the servers' cards cannot be told apart")
        # What the caller gets, with the card that it came from.
        self.wire = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, 0)
        only_of(self.wire, self.host)
        self.wire.bind((f"ayw{net}", 0x0800))
        self.wire.setblocking(False)

    def log(self, *event):
        self.events.append(event)
        print(*(x.hex() if isinstance(x, bytes) else x for x in event), flush=True)

    def start(self, n, command):
        p = subprocess.Popen(["bash", "tests/qemu/server.sh", "ssh", str(n), command],
                             stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.procs.append(p)
        return p

    def qmp(self, command):
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(10)
            s.connect(str(self.qmp_at))
            with s.makefile("rwb") as f:
                f.readline()
                for op in ["qmp_capabilities", command]:
                    f.write(json.dumps({"execute": op}).encode() + b"\n")
                    f.flush()
                    while True:
                        said = json.loads(f.readline())
                        if "error" in said:
                            raise ValueError(said)
                        if "return" in said:
                            break
                return said["return"]

    def is_gone(self):
        """The fence of this rig: the source stands still, or its process has ended."""
        if self.kind == "off":
            return re.search("^pid=$", server("show", self.source), re.M) is not None
        return self.qmp("query-status")["status"] == "paused"

    def relay(self):
        """Carries bytes between the neighbour and the third server until the neighbour says something to the rig."""
        src = self.voter.stdout
        while True:
            tag = exact(src, 1)
            if tag == b"N":
                copy(src, self.memory.stdin, 16)
            elif tag in (b"W", b"R"):
                header = exact(src, 24)
                size, = struct.unpack("<Q", header[-8:])
                self.memory.stdin.write(tag + header)
                if tag == b"W":
                    self.memory.stdin.write(exact(src, size))
                else:
                    self.memory.stdin.flush()
                    copy(self.memory.stdout, self.voter.stdin, size)
            elif tag == b"F":
                epoch, = struct.unpack("<Q", exact(src, 8))
                gone = self.is_gone() if epoch > 2 else True
                print("fence", epoch, "the source is gone" if epoch > 2 and gone else gone, flush=True)
                self.voter.stdin.write(bytes([gone]))
                self.voter.stdin.flush()
            elif tag in (b"O", b"T"):
                return tag, *struct.unpack("<QQ", exact(src, 16)), exact(src, 32)
            elif tag in (b"L", b"H"):
                return tag, struct.unpack("<Q", exact(src, 8))[0]
            elif tag == b"X":
                return tag, exact(src, struct.unpack("<Q", exact(src, 8))[0]).decode()
            elif tag == b"o":
                return tag,
            else:
                raise ValueError(f"the neighbour said {tag!r}")

    def tell(self, to, data):
        to.stdin.write(data)
        to.stdin.flush()

    def listen(self):
        """An answer on the wire has to be in the memory of the last save whose gate was opened."""
        for card, payload in self.heard():
            if SAID.search(payload):
                if not self.is_saved(payload.encode()):
                    raise ValueError(f"an answer before its save was agreed: {payload!r}")
                self.answers.setdefault(payload.strip(), set()).add(card)

    def wait_and_listen(self):
        """An answer that came through a closed gate gets this long from the gate to the wire. One that takes longer is
        not told from one that left with the save that is opened next."""
        time.sleep(0.3)
        self.listen()

    def is_saved(self, payload):
        if not self.taken:
            return payload in self.opened
        self.tell(self.voter, b"H" + struct.pack("<Q", len(payload)) + payload)
        return self.relay() == (b"H", 1)

    def heard(self):
        found = []
        while True:
            try:
                frame = self.wire.recv(65536)
            except BlockingIOError:
                # The socket counts what it dropped since it was asked last.
                _, dropped = struct.unpack("II", self.wire.getsockopt(263, 6, 8))
                if dropped:
                    raise ValueError(f"{dropped} frames of the machine were not seen")
                return found
            head = 14 + (frame[14] & 15) * 4
            if frame[23] not in (6, 17):
                continue
            body = head + (8 if frame[23] == 17 else (frame[head + 12] >> 4) * 4)
            to, source = (":".join(f"{b:02x}" for b in frame[at:at + 6]) for at in (0, 6))
            text = frame[body:].decode("ascii", "replace")
            if frame[26:30] == socket.inet_aton(self.host):
                found.append((source, text))
            elif self.taken:
                self.asked.append((round(time.monotonic(), 1), to, text))

    def waiting(self):
        if self.taken:
            self.tell(self.voter, b"L")
            return self.relay()[1]
        self.tell(self.cuts, b"L")
        return struct.unpack("<Q", exact(self.cuts.stdout, 8))[0]

    def save(self, first=False):
        """One instant of the machine, saved and agreed. Only then its frames of that instant may leave."""
        if self.taken:
            self.tell(self.voter, b"S")
            _, owner, number, digest = self.relay()
            self.log("save", owner, number, digest)
            self.wait_and_listen()
            self.tell(self.voter, b"\x01")
            if self.relay() != (b"o",):
                raise ValueError("the neighbour's gate did not open")
        else:
            self.tell(self.cuts, b"S")
            head = exact(self.cuts.stdout, 16)
            if first:
                identity = int.from_bytes(hashlib.sha256(b"door-live").digest()[:8], "little")
                boots = [int.from_bytes(hashlib.sha256(on(n, "cat /proc/sys/kernel/random/boot_id").encode())
                                        .digest()[:8], "little") for n in (self.source, self.neighbour)]
                self.voter.stdin.write(struct.pack("<QQQQ", identity, *boots, self.length))
            else:
                self.voter.stdin.write(b"S")
            self.voter.stdin.write(head)
            image = copy(self.cuts.stdout, self.voter.stdin, self.length - 16)
            _, owner, number, digest = self.relay()
            if (owner, number) != struct.unpack("<QQ", head):
                raise ValueError("agreed on another instant")
            self.log("save", owner, number, digest)
            self.wait_and_listen()
            self.tell(self.cuts, struct.pack("<QQ", owner, number))
            if exact(self.cuts.stdout, 6) != b"opened":
                raise ValueError("the gate did not open")
            self.opened = image
        self.log("open", owner, number)

    def until(self, ready, seconds=60):
        """Saves whenever a frame of the machine waits, until `ready` has an answer."""
        began = time.monotonic()
        while time.monotonic() - began < seconds:
            if (said := ready()) is not None:
                return said
            if self.waiting():
                self.save()
            else:
                time.sleep(0.05)
        heard = self.heard()
        if self.taken:
            self.look()
        raise ValueError(f"no answer after {seconds} s, heard since the last save: {heard}")

    def look(self):
        """Where a question or its answer was lost: what went to the machine, and who knows which way to it."""
        print("cards:", self.cards, "sent to the machine:", self.asked, "came from it:", self.answers, flush=True)
        ours = subprocess.run(["ip", "neigh", "show", self.host], stdout=subprocess.PIPE, text=True, check=False).stdout
        print("this computer:", ours.strip(), flush=True)
        print("the neighbour:", on(self.neighbour, "ip neigh; ip route get " + self.host + "; ip -s link show cpu0; "
                                   "nstat -az IpForwDatagrams IpOutNoRoutes IpExtInNoRoutes | tail -n +2"), flush=True)

    def answered(self, question, said):
        """The answer as the caller has it, and the card that it came from."""
        said = said.strip()
        self.listen()
        cards = self.answers.get(said, set())
        name, who, count, seconds, millis = SAID.fullmatch(said).groups()
        if name != question or len(cards) != 1:
            raise ValueError(f"{said!r} came from {cards}")
        n = self.cards[cards.pop()]
        self.log("answer", n, who, int(count), int(seconds) * 1000 + int(millis))
        print(f"answer from server {n}: {said}", flush=True)

    def up(self):
        """Asks until the machine's program listens. A machine that starts loses questions, so these are not counted."""
        asked = began = time.monotonic()
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as caller:
            caller.connect((self.host, PORT))
            caller.setblocking(False)

            def ready():
                nonlocal asked
                try:
                    if time.monotonic() >= asked:
                        asked = time.monotonic() + 2
                        caller.send(b"ready")
                    return caller.recv(1024) == b"ready\n" or None
                except (BlockingIOError, ConnectionRefusedError):
                    return None
            self.until(ready, 120)
        print(f"the machine listens after {time.monotonic() - began:.0f} s", flush=True)

    def ask(self, question):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as caller:
            caller.connect((self.host, PORT))
            caller.setblocking(False)
            caller.send(question.encode())

            def ready():
                try:
                    return caller.recv(1024).decode()
                except BlockingIOError:
                    return None
            self.answered(question, self.until(ready))

    def line(self, question):
        """The same over the one connection that is open since before the takeover."""
        self.connection.sendall(question.encode() + b"\n")

        def ready():
            try:
                data = self.connection.recv(1024).decode()
            except BlockingIOError:
                return None
            if not data:
                raise ValueError("the machine closed the connection")
            return data
        self.answered(question, self.until(ready))

    def connect(self):
        self.connection = socket.socket()
        self.connection.setblocking(False)
        self.connection.connect_ex((self.host, PORT))

        def ready():
            try:
                self.connection.getpeername()
                return True
            except OSError:
                return None
        self.until(ready)

    def at_home(self, patience):
        """A caller on the source itself, whose way to the machine never leaves that server."""
        ask = (f"import socket; s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM); s.settimeout({patience}); "
               f"s.sendto(b'home',('{self.host}',{PORT})); print(s.recv(1024).decode().strip())")
        p = subprocess.Popen(["bash", "tests/qemu/server.sh", "ssh", str(self.source),
                              f"python3 -I -c {shlex.quote(ask)} 2>&1 | tail -1"], stdout=subprocess.PIPE, text=True)
        self.procs.append(p)
        return p

    def prepare(self):
        run = f"systemd-run --quiet --collect --unit door-live --setenv NO_COLOR=1 --property StandardOutput=append:/root/live.txt " \
              f"--property StandardError=append:/root/live.txt {AT}/door-live source {AT} {self.host} {PORT} {MIB}"
        on(self.source, run)
        on(self.source, "for _ in $(seq 100); do [ ! -s /run/door-live/take ] || exit 0; "
                        "systemctl is-active --quiet door-live || break; sleep 0.2; done; cat /root/live.txt >&2; exit 1")
        kind = "take-over" if self.kind in ("off", "early") else self.kind
        self.cuts = self.start(self.source, f"{AT}/door-live cuts")
        self.length, = struct.unpack("<Q", exact(self.cuts.stdout, 8))
        self.voter = self.start(self.neighbour, f"{AT}/door-live neighbour {AT} {kind}")
        self.memory = self.start(self.other, f"python3 -I {AT}/live.py third")
        self.save(first=True)

    def know_the_old_card(self, taken):
        """The caller's Linux learned a moment ago which card has the address, at every instant of the take-over."""
        shown = subprocess.run(["ip", "-j", "neigh", "show", self.host], stdout=subprocess.PIPE, check=True).stdout
        entry, = json.loads(shown)
        while not taken.wait(0.2):
            for state in ("stale", "reachable"):
                subprocess.run(["ip", "neigh", "change", self.host, "dev", entry["dev"], "nud", state], check=True)

    def take_away(self):
        if self.kind == "off":
            server("down", self.source, "--hard")
        else:
            self.qmp("stop")
        taken = threading.Event()
        known = threading.Thread(target=self.know_the_old_card, args=(taken,))
        known.start()
        try:
            self.tell(self.voter, b"T")
            began = time.monotonic()
            said = self.relay()
        finally:
            taken.set()
            known.join()
        print(f"{said[0].decode()} after {time.monotonic() - began:.1f} s", flush=True)
        return said

    def run(self):
        self.prepare()
        self.up()
        if self.kind == "early":
            return self.early()
        self.ask("1")
        self.connect()
        self.line("2")
        if self.kind == "take-over":
            # The control for what the source is asked after the takeover: before it, this caller gets its answer.
            p = self.at_home(50)
            self.until(p.poll)
            answer = p.stdout.read().strip()
            said = SAID.fullmatch(answer)
            if not said:
                raise ValueError(f"the caller on the source got no answer: {answer}")
            self.log("answer", self.source, said[2], int(said[3]), int(said[4]) * 1000 + int(said[5]))
        self.ask("3")
        said = self.take_away()
        if self.kind in ("alone", "changed"):
            return self.refused(said)
        if said[0] != b"T":
            raise ValueError(f"not taken over: {said}")
        self.log("recovered", *said[1:])
        self.listen()
        self.taken = True
        self.ask("4")
        self.line("5")
        if self.kind == "take-over":
            self.old_server()
        else:
            self.log("refused")
        self.ask("6")
        self.line("7")
        self.tell(self.voter, b"E")
        evidence(self.events, self.source, self.neighbour)
        print(f"PASSED {self.kind}", flush=True)

    def early(self):
        """The controls of `listen`: it passes an answer that its save let out late, and finds one that left early."""
        with (socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as closed,
              socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as caller):
            for to, port in ((closed, PORT + 1), (caller, PORT)):
                to.connect((self.host, port))
                to.setblocking(False)

            def refused():
                try:
                    return closed.recv(1)
                except ConnectionRefusedError:
                    return True
                except BlockingIOError:
                    return None
            for _ in range(5):
                caller.send(b"beside")
                closed.send(b"nothing listens here")
                self.until(refused)
                time.sleep(0.1)
                late = [payload for _, payload in self.heard() if SAID.search(payload)]
                if late:
                    break
            if not late or not all(self.is_saved(payload.encode()) for payload in late):
                raise ValueError(f"no answer left with the refusal, or not with its save: {late}")
            print(f"left beside a refusal, unread until now, and in the opened save: {late}", flush=True)
            while self.waiting():
                self.save()
            self.listen()
            caller.send(b"early")
            began, openings = time.monotonic(), 0
            while time.monotonic() - began < 30:
                if self.waiting():
                    # This instant goes to no neighbour, so nothing of it is agreed.
                    self.tell(self.cuts, b"S")
                    head = exact(self.cuts.stdout, 16)
                    exact(self.cuts.stdout, self.length - 16)
                    self.tell(self.cuts, head)
                    if exact(self.cuts.stdout, 6) != b"opened":
                        raise ValueError("the gate did not open")
                    openings += 1
                try:
                    self.wait_and_listen()
                except ValueError as found:
                    if "early start=" not in str(found):
                        raise
                    print(f"PASSED early: found {found}", flush=True)
                    return
            raise ValueError(f"no answer left without an agreed save, or it was not found: {openings} openings, "
                             f"the caller has {self.got(caller)}")

    def got(self, caller):
        """All that lies unread at a caller."""
        found = []
        while True:
            try:
                found.append(caller.recv(1024))
            except (BlockingIOError, ConnectionRefusedError):
                return found

    def old_server(self):
        """It comes back with its machine as it stood, and knows nothing of the vote."""
        self.qmp("cont")
        time.sleep(2)
        p = self.at_home(10)
        said = p.communicate(timeout=30)[0].strip()
        look = on(self.source, f"{AT}/door-live look")
        print(f"old server, asked at home: {said}. Its gate: {look}", flush=True)
        if SAID.search(said) or not re.fullmatch(r"owner=2 waiting=[1-9]\d* refused=false", look):
            raise ValueError("the old machine answered, or was not there to answer")
        print("old server, told of owner 3:", on(self.source, f"{AT}/door-live refuse"), flush=True)
        said = self.at_home(10).communicate(timeout=30)[0].strip()
        look = on(self.source, f"{AT}/door-live look")
        print(f"old server, asked again: {said}. Its gate: {look}", flush=True)
        if SAID.search(said) or not look.endswith("refused=true"):
            raise ValueError("the old machine answered after the refusal")
        self.log("refused")

    def refused(self, said):
        """The controls: the same without the vote, or with one bit of the memory changed."""
        wanted = {"alone": "the vote: cannot determine the owner, the start: not started: this server does not hold the "
                           "vote for the machine",
                  "changed": "not started: the image is not the one that the vote chose"}[self.kind]
        if said != (b"X", wanted) or self.voter.wait(timeout=20):
            raise ValueError(f"not refused as it has to be: {said}")
        print(f"refused: {said[1]}", flush=True)
        monitors = on(self.neighbour, "pgrep -xc virtax-vmm || true")
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as caller:
            caller.connect((self.host, PORT))
            caller.settimeout(6)
            caller.send(b"4")
            try:
                data = caller.recv(1024)
                raise ValueError(f"somebody answered: {data!r}")
            except (TimeoutError, OSError) as none:
                print(f"request 4: no answer ({none}), monitors on server {self.neighbour}: {monitors}", flush=True)
        if monitors != "0":
            raise ValueError("a monitor runs on the neighbour")
        self.qmp("cont")
        if on(self.source, "pgrep -xc virtax-vmm") != "1":
            raise ValueError("the count of monitors says nothing")
        print(f"PASSED {self.kind}: refused by name, and nothing was started", flush=True)

    def end(self):
        for p in self.procs:
            if p.poll() is None:
                p.terminate()
                p.wait(timeout=15)


if __name__ == "__main__":
    if sys.argv[1:] == ["third"]:
        third()
    else:
        trial = Trial(sys.argv[1], *map(int, sys.argv[2:5]))
        try:
            trial.run()
        finally:
            trial.end()
