"""The identical program runs on the boot disk and in the Linux socket tests."""
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import time


def sha(data):
    return sha256(data).hexdigest()


def advance(previous, count, nonce):
    # Fixed widths keep the caller's sequence unambiguous.
    return sha(bytes.fromhex(previous) + count.to_bytes(8) + bytes.fromhex(nonce))


def marker():
    disk = Path("witness.disk")
    if not disk.exists():
        with disk.open("xb") as f:
            f.write(secrets.token_bytes(32))
            f.flush()
            os.fsync(f.fileno())
        fd = os.open(".", os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    data = disk.read_bytes()
    if len(data) != 32:
        raise ValueError("disk marker")
    return sha(data)


def serve(conn, shell, identity):
    def send(**record):
        conn.sendall(json.dumps(record).encode() + b"\n")

    def ask(nonce):
        shell.stdin.write(f"{session} {word} {nonce}\n")
        shell.stdin.flush()
        a, b, verifier, proof = shell.stdout.readline().split()
        return dict(shell_hash=a, ram_hash=b, proof=proof), verifier

    conn.settimeout(150)
    with conn.makefile("rb") as stream:
        hello = json.loads(stream.readline(1024))
        session, word = hello["session"], hello["word"]
        if any(len(bytes.fromhex(x)) != 32 or len(x) != 64 for x in (session, word)):
            raise ValueError("bad handshake")
        hashes, verifier = ask(session)
        send(**identity, **hashes, verifier=verifier)
        if hello["mode"] == "inspect":
            return
        chain = session
        count = 0
        pulse = None
        while True:
            if pulse:
                time.sleep(0.2)
                op, nonce, pulse = "pulse", pulse, None
            else:
                line = stream.readline(1024)
                if not line:
                    return
                req = json.loads(line)
                op, nonce = req["op"], req["nonce"]
                if req["count"] != count + 1 or len(bytes.fromhex(nonce)) != 32:
                    raise ValueError("bad message")
            count += 1
            chain = advance(chain, count, nonce)
            hashes, _ = ask(chain)
            send(**identity, **hashes, clock=time.monotonic_ns(),
                 count=count, chain=chain, op=op)
            if op == "arm":
                pulse = sha(bytes.fromhex(nonce))
            if op == "finish":
                return


def main():
    port = int(sys.argv[1])
    source = sys.argv[2] if len(sys.argv) > 2 else Path(__file__).with_name("guest.sh").read_text()
    if not any(r.split()[1:3] == ["/dev/shm", "tmpfs"]
               for r in Path("/proc/mounts").read_text().splitlines()):
        if not port:
            raise RuntimeError("socket tests need tmpfs")
        Path("/dev/shm").mkdir(exist_ok=True)
        subprocess.run(["mount", "-t", "tmpfs", "tmpfs", "/dev/shm"], check=True, timeout=5)
    with subprocess.Popen(["sh", "-c", source], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, text=True) as shell:
        identity = dict(boot=Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
                        start_ticks=int(Path(f"/proc/{shell.pid}/stat").read_text().split()[21]),
                        pid=shell.pid, disk=marker(), build=sha(source.encode()))
        with socket.create_server(("localhost" if not port else "", port)) as server:
            print(server.getsockname()[1], flush=True)
            while shell.poll() is None:
                conn, _ = server.accept()
                with conn:
                    try:
                        serve(conn, shell, identity)
                    except (OSError, ValueError, KeyError, TypeError):
                        try:
                            conn.sendall(b'{"error":"guest_error"}\n')
                        except OSError:
                            pass


if __name__ == "__main__":
    main()
