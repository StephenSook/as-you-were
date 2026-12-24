# SPDX-License-Identifier: Apache-2.0
"""Component trial. A real monitor and two peer memories. No worker restore."""
import hashlib
import json
import os
from pathlib import Path
import socket
import struct
import subprocess
import sys


def evidence(events):
    answers = []
    saved = opened = recovered = None
    refused = False
    for tag, *data in events:
        if refused or (recovered and tag != "refused"):
            raise ValueError("late effect")
        if tag == "save" and (not saved or data[0] > saved[0]) and len(data[1]) == 32:
            saved = data
        elif tag == "open" and saved and data[0] == saved[0] and opened != data:
            opened = data
        elif tag == "answer" and opened and opened[0] == saved[0]:
            answers.append(data[0])
        elif tag == "recovered" and saved and data == saved:
            recovered = data
        elif tag == "refused" and recovered:
            refused = True
        else:
            raise ValueError(tag)
    if not refused or not answers or answers != list(range(1, len(answers)+1)):
        raise ValueError("incomplete or wrong answer list")


def exact(stream, size):
    data = stream.read(size)
    if len(data) != size:
        raise EOFError(f"short read {len(data)} of {size}")
    return data


def copy(source, target, size):
    while size:
        chunk = exact(source, min(size, 1 << 20))
        target.write(chunk)
        size -= len(chunk)
    target.flush()


def peer():
    src, dst = sys.stdin.buffer, sys.stdout.buffer
    votes, saves = struct.unpack("<QQ", exact(src, 16))
    if not 0 < votes <= 65536 or not 0 < saves <= 3 << 30:
        raise ValueError("region size")
    regions = {2: bytearray(votes), 4: bytearray(saves)}
    for _ in range(10_000_000):
        op = src.read(1)
        if not op:
            return
        slot, off, size = struct.unpack("<QQQ", exact(src, 24))
        if not 0 < size <= len(regions[slot]) - off:
            raise ValueError("range")
        buf = memoryview(regions[slot])[off:off+size]
        if op == b"W":
            buf[:] = exact(src, size)
        elif op == b"R":
            dst.write(buf)
            dst.flush()
        else:
            raise ValueError("operation")
    raise ValueError("operation limit")


def vm(n, cmd):
    return ["bash", "tests/qemu/server.sh", "ssh", str(n), cmd]


def qmp(path, command):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(10)
        s.connect(str(path))
        with s.makefile("rwb") as f:
            if "QMP" not in json.loads(f.readline()):
                raise ValueError("not QMP")
            for op in ["qmp_capabilities", command]:
                f.write(json.dumps({"execute": op}).encode()+b"\n")
                f.flush()
                for _ in range(32):
                    response = json.loads(f.readline())
                    if "error" in response:
                        raise ValueError(response)
                    if "return" in response:
                        break
                else:
                    raise ValueError("QMP did not answer")
            return response["return"]


def relay(voter, other, path):
    src = voter.stdout
    for _ in range(2_000_000):
        tag = exact(src, 1)
        if tag == b"N":
            copy(src, other.stdin, 16)
        elif tag in (b"W", b"R"):
            header = exact(src, 24)
            size, = struct.unpack("<Q", header[-8:])
            other.stdin.write(tag+header)
            if tag == b"W":
                other.stdin.write(exact(src, size))
            else:
                other.stdin.flush()
                copy(other.stdout, voter.stdin, size)
        elif tag == b"F":
            epoch, = struct.unpack("<Q", exact(src, 8))
            status = qmp(path, "query-status")["status"]
            if (epoch, status) not in [(2, "running"), (3, "paused")]:
                raise ValueError("source not fenced")
            print("fence", epoch, status, flush=True)
            voter.stdin.write(b"\x01")
            voter.stdin.flush()
        elif tag in (b"O", b"T"):
            return tag, *struct.unpack("<QQ", exact(src, 16)), exact(src, 32)
        else:
            raise ValueError("bad peer reply")
    raise ValueError("relay limit")


def silence(caller):
    caller.settimeout(0.25)
    try:
        data = caller.recv(1024)
    except TimeoutError:
        return
    raise ValueError(f"unexpected answer {data!r}")


def trial(source, dest, mirror, host, port, machine, monitor):
    path = Path(os.environ["AYW_STATE"]) / f"ayw{os.environ['AYW_NET']}-{source}" / "qmp"
    if not monitor.startswith("/run/virtax/vmm/") or not monitor.endswith(".sock"):
        raise ValueError("monitor")
    import shlex
    gate = "/opt/check/door-gate " + shlex.quote(monitor) + " 2"
    events = []
    procs = []

    def start(n, command):
        p = subprocess.Popen(vm(n, command), stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        procs.append(p)
        return p

    def log(*event):
        events.append(event)
        print(*(x.hex() if isinstance(x, bytes) else x for x in event), flush=True)

    def identity(value):
        return int.from_bytes(hashlib.sha256(value).digest()[:8], "little")

    def boot(n):
        return identity(subprocess.check_output(vm(n, "cat /proc/sys/kernel/random/boot_id"), timeout=20))

    def lanes_now():
        cmd = "/opt/check/save-cost look " + shlex.quote(monitor)
        lines = subprocess.check_output(vm(source, cmd), timeout=20).splitlines()
        lanes = [json.loads(row) for row in lines]
        if not lanes or any(l["owner"] != 2 or l["lost"] for l in lanes):
            raise ValueError("missing or lossy gate")
        print("queues", [(l["next"], l["open_to"], l["waiting_to"]) for l in lanes], flush=True)
        return lanes

    def warm():
        # Before protection there is only a startup probe. Drain the boot
        # traffic to establish the guest route. Close this socket for good.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.settimeout(0.5)
            for _ in range(15):
                probe.sendto(b"warm", (host, int(port)))
                for lane in lanes_now():
                    if lane["waiting_to"] > lane["open_to"]:
                        cmd = shlex.join(["/opt/check/save-cost", "open", monitor, "2",
                                          lane["net"], str(lane["queue"]), str(lane["waiting_to"])])
                        subprocess.run(vm(source, cmd), check=True, timeout=20)
                try:
                    data, remote = probe.recvfrom(1024)
                except TimeoutError:
                    continue
                if data != b"warm" or remote != (host, int(port)):
                    raise ValueError("wrong startup probe")
                print("startup probe received", flush=True)
                return
            raise ValueError("no startup probe")

    def capture(first):
        client = start(source, gate)
        header = exact(client.stdout, 32)
        owner, instant, ram, state = struct.unpack("<QQQQ", header)
        if owner != 2 or not 0 < ram <= 768 << 20 or not 0 < state <= 2 << 20:
            raise ValueError("cut size or owner")
        print("captured", instant, ram, state, flush=True)
        if first:
            voter.stdin.write(struct.pack("<QQQQ", identity(machine.encode()), boot(source),
                                          boot(dest), 32+ram+(2 << 20)))
        else:
            voter.stdin.write(b"S")
        voter.stdin.write(header)
        copy(client.stdout, voter.stdin, ram+state)
        voter.stdin.write(bytes((2 << 20)-state))
        voter.stdin.flush()
        tag, who, saved, digest = relay(voter, other, path)
        if (tag, who, saved) != (b"O", owner, instant):
            raise ValueError("different permit")
        log("save", saved, digest)
        silence(caller)
        client.stdin.write(struct.pack("<QQ", who, saved))
        client.stdin.close()
        if exact(client.stdout, 6) != b"opened" or client.wait(timeout=10):
            raise ValueError("gate did not open")
        log("open", instant)

    stopped = False
    try:
        warm()
        voter = start(dest, "/opt/check/neighbour")
        other = start(mirror, "python3 -I /opt/check/live.py peer")
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as caller:
            caller.connect((host, int(port)))
            capture(True)
            for i in range(1, 4):
                caller.send(str(i).encode())
                silence(caller)
                for _ in range(3):
                    if not any(l["waiting_to"] > l["open_to"] for l in lanes_now()):
                        raise ValueError("no queued frame from the machine")
                    capture(False)
                    caller.settimeout(5)
                    try:
                        reply = caller.recv(1024)
                    except TimeoutError:
                        # A reply can depend on a frame sent under an earlier instant.
                        # Only another waiting frame earns a new cut. Never resend.
                        continue
                    log("answer", int(reply))
                    break
                else:
                    raise ValueError("no answer after the queued frames")
            qmp(path, "stop")
            stopped = True
            voter.stdin.write(b"T")
            voter.stdin.flush()
            tag, new, saved, digest = relay(voter, other, path)
            if (tag, new) != (b"T", 3) or voter.wait(timeout=20):
                raise ValueError("no takeover")
            log("recovered", saved, digest)
            other.stdin.close()
            if other.wait(timeout=20):
                raise ValueError("mirror stopped")
            qmp(path, "cont")
            stopped = False
            denied = subprocess.check_output(vm(source, f"{gate} {new}"), timeout=30)
            if denied.strip() != b"refused":
                raise ValueError("owner not refused")
            caller.send(b"4")
            silence(caller)
            log("refused")
            evidence(events)
            print("INCOMPLETE: no worker Take or Start on destination", flush=True)
    finally:
        if stopped:
            qmp(path, "cont")
        for p in procs:
            if p.poll() is None:
                p.terminate()
                p.wait(timeout=15)


if __name__ == "__main__":
    if sys.argv[1:] == ["peer"]:
        peer()
    else:
        trial(*sys.argv[1:])
