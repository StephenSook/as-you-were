"""The identical program runs on the boot disk and in the Linux socket tests."""
from hashlib import sha256
import json
from mmap import mmap
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import threading
import time

IDLE = 150  # seconds without a word from the caller. More than it may wait for one of ours.
BLOCK = 4096
BUSY = threading.Lock()  # There is one shell and one set of devices for all connections.


def sha(data):
    return sha256(data).hexdigest()


def advance(previous, count, nonce):
    # Fixed widths keep the caller's sequence unambiguous.
    return sha(bytes.fromhex(previous) + count.to_bytes(8) + bytes.fromhex(nonce))


def store(path, data, flags):
    """Confirmed means: synced to the disk before anybody hears of it."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | flags, 0o600)
    try:
        if os.write(fd, data) != len(data):
            raise OSError("short write")
        os.fsync(fd)
    finally:
        os.close(fd)
    if flags & os.O_EXCL:  # The name of a new file is part of its folder.
        fd = os.open(".", os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def record(chain):
    """A number fills a block of its own. Two in one block would heal each other: Linux writes the
    whole block again from its memory with the next number, also one that the disk had lost."""
    return bytes.fromhex(chain) * (BLOCK // 32)


def stored(path):
    """What the disk itself holds. The guest's memory survives a takeover, and with it Linux' copy
    of each file. An ordinary read would show that copy, even for a disk that lost every write."""
    data = b""
    fd = os.open(path, os.O_RDONLY | os.O_DIRECT)
    try:
        with mmap(-1, 256 * BLOCK) as space:
            while n := os.preadv(fd, [space], len(data)):
                data += space[:n]
                if n % BLOCK:
                    break  # The end of a file that is no whole number of blocks.
    finally:
        os.close(fd)
    return data


def marker():
    """A random value on the disk since the first start of the machine. A new connection gets it from the disk again."""
    data = stored("witness.disk")
    if len(data) != 32:
        raise ValueError("disk marker")
    return sha(data)


def starts():
    return int(stored("witness.starts"))


def started():
    """virtax keeps no count of a machine's starts. This one lies on the machine's own disk,
    in one place, so that a second copy of the machine would change it under the first one."""
    count = starts() if Path("witness.starts").exists() else 0
    store("witness.starts", b"%8d" % (count + 1), 0)


class Console(threading.Thread):
    """Repeats the newest line on the serial port for a while: who begins to listen late hears it too.
    A port that takes nothing more holds up this thread and never the answers."""

    def __init__(self, path):
        super().__init__(daemon=True)
        self.path, self.line, self.fresh = path, None, threading.Event()

    def say(self, line):
        self.line = line
        self.fresh.set()

    def run(self):
        while self.fresh.wait():
            self.fresh.clear()
            for _ in range(400):
                try:
                    fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | os.O_NOCTTY)
                    try:
                        os.write(fd, self.line.encode() + b"\r\n")
                    finally:
                        os.close(fd)
                except OSError:
                    pass  # The other end of the port decides whether it was printed.
                if self.fresh.wait(0.1):
                    break


def ledger(session):
    """Each session has a file of its own, so a later caller finds out what became of its numbers."""
    return Path("witness.numbers-" + session[:16])


def devices(chain, counters, console, numbers):
    with BUSY:
        return probe(chain, counters, console, numbers)


def probe(chain, counters, console, numbers):
    # A runnable task on one healthy processor says nothing about the others. Nor does its timer:
    # a processor that another one wakes up still counts when its own timer is dead.
    allowed = os.sched_getaffinity(0)
    timers = {}
    try:
        for cpu in sorted(allowed):
            os.sched_setaffinity(0, {cpu})
            counters[str(cpu)] = counters.get(str(cpu), 0) + 1
            start = time.monotonic_ns()
            time.sleep(0.01)
            timers[str(cpu)] = [start, time.monotonic_ns()]
    finally:
        os.sched_setaffinity(0, allowed)

    store("witness.write", record(chain), os.O_TRUNC)
    data = stored(numbers) if numbers and numbers.exists() else b""
    line = "witness-" + chain
    console.say(line)
    return dict(cpus=counters.copy(), timers=timers, readback=sha(stored("witness.write")),
                kept=[len(data), sha(data)], starts=starts(),
                console=line, kernel=os.uname().release)


def serve(conn, shell, identity, counters, console):
    def send(**record):
        conn.sendall(json.dumps(record).encode() + b"\n")

    def ask(nonce, word="-"):
        with BUSY:
            shell.stdin.write(f"{session} {word} {nonce}\n")
            shell.stdin.flush()
            a, b, verifier, proof, answer = shell.stdout.readline().split()
        return dict(shell_hash=a, ram_hash=b, proof=proof, word=answer), verifier

    def digest(text):
        if len(bytes.fromhex(text)) != 32 or len(text) != 64:
            raise ValueError("bad handshake")
        return text

    conn.settimeout(IDLE)
    with conn.makefile("rb") as stream, socket.socket() as reverse:
        hello = json.loads(stream.readline(1024))
        session, mode = digest(hello["session"]), hello["mode"]
        hashes, verifier = ask(session, digest(hello["word"]) if mode == "tell" else "-")
        about = dict(identity, disk=marker(), **hashes, verifier=verifier,
                     cpus=len(os.sched_getaffinity(0)), starts=starts())
        if mode in ("tell", "look"):  # Only the first of the two brought a word. Neither writes anything.
            send(**about)
            return
        if mode == "inspect":
            earlier = hello["numbers"] and ledger(digest(hello["numbers"]))
            send(**about, devices=devices(session, counters, console, earlier))
            return
        port = hello["port"]
        if not 1024 <= port <= 65535:
            raise ValueError("listener")
        # A small disk has room for the last sessions, not for all.
        for old in sorted(Path(".").glob("witness.numbers-*"), key=lambda p: p.stat().st_mtime_ns)[:-2]:
            old.unlink()
        numbers = ledger(session)
        store(numbers, b"", os.O_EXCL)
        reverse.settimeout(5)
        reverse.connect((conn.getpeername()[0], port))
        reverse.settimeout(IDLE)
        nonces = reverse.makefile("rb")  # Reads on until all of it is there, also if it comes in pieces.
        send(**about)
        chain = session
        count = 0
        pulse = None
        while True:
            if pulse:
                time.sleep(wait)
                op, nonce, pulse = "pulse", pulse, None
            else:
                line = stream.readline(1024)
                if not line:
                    return
                req = json.loads(line)
                op, nonce = req["op"], req["nonce"]
                if req["count"] != count + 1 or len(bytes.fromhex(nonce)) != 32:
                    raise ValueError("bad message")
                if op == "arm":
                    wait = req["wait_ms"] / 1000
                    if not 0 <= wait <= 1:
                        raise ValueError("wait")
            count += 1
            chain = advance(chain, count, nonce)
            if op != "pulse" and nonces.read(32) != bytes.fromhex(nonce):
                raise ValueError("reverse request")
            # What does the disk have of the numbers before this one? It is asked before anything more is written,
            # or a lost one could be there again when somebody looks.
            found = stored(numbers)
            # Each number is on the disk before it is confirmed.
            store(numbers, record(chain), os.O_APPEND)
            hashes, _ = ask(chain)
            progress = {}
            if count == 1 or op == "challenge":
                progress["devices"] = devices(chain, counters, console, numbers)
            reverse.sendall(json.dumps(dict(count=count, chain=chain)).encode() + b"\n")
            send(**identity, **hashes, clock=time.monotonic_ns(),
                 count=count, chain=chain, op=op, found=[len(found), sha(found)], **progress)
            if op == "arm":
                pulse = sha(bytes.fromhex(nonce))
            if op == "finish":
                return


def answer(conn, *about):
    with conn:
        try:
            serve(conn, *about)
        except (OSError, ValueError, KeyError, TypeError):
            try:
                conn.sendall(b'{"error":"guest_error"}\n')
            except OSError:
                pass


def main():
    port = int(sys.argv[1])
    source = sys.argv[2] if len(sys.argv) > 2 else Path(__file__).with_name("guest.sh").read_text()
    # Without a name this is a test on Linux itself, and its own console is not ours to write to.
    console = Console(sys.argv[3] if len(sys.argv) > 3 else "witness.console")
    console.start()
    if not any(r.split()[1:3] == ["/dev/shm", "tmpfs"]
               for r in Path("/proc/mounts").read_text().splitlines()):
        if not port:
            raise RuntimeError("socket tests need tmpfs")
        Path("/dev/shm").mkdir(exist_ok=True)
        subprocess.run(["mount", "-t", "tmpfs", "tmpfs", "/dev/shm"], check=True, timeout=5)
    started()
    if not Path("witness.disk").exists():
        store("witness.disk", secrets.token_bytes(32), os.O_EXCL)
    with subprocess.Popen(["sh", "-c", source], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as shell:
        identity = dict(boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                        start_ticks=int(Path(f"/proc/{shell.pid}/stat").read_text().split()[21]),
                        pid=shell.pid, disk=marker(), build=sha(source.encode()))
        with socket.create_server(("localhost" if not port else "", port)) as server:
            print(server.getsockname()[1], flush=True)
            counters = {}
            while shell.poll() is None:
                conn, _ = server.accept()
                # An old connection can be dead without the guest knowing. A new one must not wait for
                # it, or a dead connection would look like a dead guest.
                threading.Thread(target=answer, args=(conn, shell, identity, counters, console),
                                 daemon=True).start()


if __name__ == "__main__":
    main()
