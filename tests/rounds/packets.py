"""The head of every packet of the two connections, as the caller's own Linux sent it and got it. The file is one
that a packet viewer opens, and its times are those of events.jsonl. The two addresses are replaced by some that are
kept free for examples. Left out are what the packets carried and the sum of TCP, which covers the addresses."""
import ctypes
import fcntl
import json
import os
from pathlib import Path
import select
import socket
import struct
import subprocess
import sys
import time

CALLER, SERVER = bytes([192, 0, 2, 1]), bytes([192, 0, 2, 2])  # RFC 5737
LONGEST = 120  # bytes: the longest heads of IP and TCP together
# The form of the file is pcap: times in ns, and each packet begins with the head of IP.
START = struct.pack("<IHHiIII", 0xA1B23C4D, 2, 4, 0, 0, LONGEST, 101)
FIN, SYN, RST, ACK = 1, 2, 4, 16
# What Python has no names for: asm-generic/socket.h, linux/sockios.h, linux/if_ether.h, linux/if_packet.h
ATTACH_FILTER, FORCE_BUFFER, STAMPS, ADDRESSES, EVERY, OF_PACKETS, NUMBERS = 26, 33, 35, 0x8912, 3, 263, 6
QUEUE = 8 * 2**20  # bytes that may wait for the writer. A round sends far less than that in a second.
INEXACT = 5 * 10**6  # ns: the times in the file are nearer than that to those of the caller.
COUNTED = ("ActiveOpens", "PassiveOpens", "EstabResets", "OutRsts", "RetransSegs", "TCPSynRetrans", "TCPTimeouts")


def counted():
    """What this Linux counted on all connections of its network namespace, those of ssh too."""
    found = {}
    for name in ("snmp", "netstat"):
        lines = Path("/proc/net", name).read_text().splitlines()
        for names, values in zip(lines[::2], lines[1::2]):
            if names.startswith("Tcp"):
                found.update(zip(names.split()[1:], map(int, values.split()[1:])))
    return {name: found[name] for name in COUNTED}


def way(target):
    """Our own address on the way to this one, and that one as numbers."""
    host, sep, port = target.rpartition(":")
    if not host or not sep:
        raise ValueError("target")
    there = socket.getaddrinfo(host, int(port), socket.AF_INET, socket.SOCK_STREAM)[0][4]
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.connect(there)  # This sends nothing.
        return s.getsockname()[0], there


def card(address):
    """The network card that has this address of ours, or None."""
    all = ctypes.create_string_buffer(2**16)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        size, _ = struct.unpack("iP", fcntl.ioctl(s, ADDRESSES, struct.pack("iP", len(all), ctypes.addressof(all))))
    for at in range(0, size, 40):
        if socket.inet_ntoa(all[at + 20 : at + 24]) == address:
            return all[at : at + 16].split(b"\0")[0].split(b":")[0].decode()  # A second address can be eth0:1.
    return None


def only(ports):
    """The rules for Linux: TCP of these ports of ours, and of a packet no more than its head."""
    ask = []
    for at in (0, 2):  # where it comes from, and where it goes
        ask.append((0x48, None, None, at))
        ask += [(0x15, "take", None, port) for port in ports]
    rules = [(0x28, None, None, 0xFFFFF000), (0x15, None, "leave", 0x800), (0x30, None, None, 9),
             (0x15, None, "leave", 6), (0x28, None, None, 6), (0x45, "leave", None, 0x1FFF),
             (0xB1, None, None, 0), *ask, (6, None, None, 0), (6, None, None, LONGEST)]
    places = dict(leave=len(rules) - 2, take=len(rules) - 1)
    return b"".join(struct.pack("HBBI", code, *(places[to] - n if to else 0 for to in (yes, no)), value)
                    for n, (code, yes, no, value) in enumerate(rules, 1))


class Capture:
    """A program of its own writes the packets, so no question of the caller waits for it. Reading packets needs
    a right that not every caller has. Only without it there is no file, and what TCP counted has to be enough."""
    def __init__(self, path, start, address, ports):
        self.writer = self.said = None
        try:
            sock = socket.socket(socket.AF_PACKET, socket.SOCK_DGRAM, 0)
        except PermissionError:
            return
        with sock:
            if (name := card(address)) is None:
                self.said = dict(failed="no_card")
                return
            rules = ctypes.create_string_buffer(only(ports))
            sock.setsockopt(socket.SOL_SOCKET, ATTACH_FILTER,
                            struct.pack("HL", len(rules) // 8, ctypes.addressof(rules)))
            try:
                sock.setsockopt(socket.SOL_SOCKET, FORCE_BUFFER, QUEUE)
            except PermissionError:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, QUEUE)
            sock.setsockopt(socket.SOL_SOCKET, STAMPS, 1)
            sock.bind((name, EVERY))
            self.writer = subprocess.Popen(
                [sys.executable, "-I", __file__, str(sock.fileno()), str(path), str(start), *map(str, ports)],
                pass_fds=[sock.fileno()], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.writer.stdout.readline()  # It is there. A packet that it reads late gets a time that is less exact.

    def stop(self):
        """How many packets it kept, how many came too fast for it, and how many were none. Or why there is no file:
        None without the right, and else what failed."""
        if self.writer:
            writer, self.writer = self.writer, None
            try:
                self.said = json.loads(writer.communicate(timeout=30)[0])
            except (ValueError, subprocess.TimeoutExpired):
                writer.kill()
                writer.wait()
                self.said = dict(failed="writer")
        return self.said


def ahead():
    """How far the caller's clock is ahead of the one that Linux stamps packets with. That one is set right all the
    time, so this is asked for each packet. If this program had to wait between the two looks, the answer is wrong
    by that much, so the quickest of some counts."""
    looks = [(time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW), time.time_ns(),
              time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)) for _ in range(5)]
    before, stamp, after = min(looks, key=lambda look: look[2] - look[0])
    return (before + after) // 2 - stamp


def head(packet, ours):
    """The heads of one packet, with the two addresses replaced. None if it is cut off or damaged: Linux shows
    those too, before it throws them away."""
    size = (packet[0] & 15) * 4
    if size < 20 or len(packet) < size + 20:
        return None
    end = size + (packet[size + 12] >> 4) * 4
    if not size + 20 <= end <= min(len(packet), int.from_bytes(packet[2:4], "big")):
        return None
    ends = (CALLER, SERVER) if int.from_bytes(packet[size : size + 2], "big") in ours else (SERVER, CALLER)
    first = bytearray(packet[:10] + bytes(2) + b"".join(ends) + packet[20:size])
    total = sum(struct.unpack(f">{size // 2}H", first))
    total = (total & 0xFFFF) + (total >> 16)
    first[10:12] = struct.pack(">H", ~(total + (total >> 16)) & 0xFFFF)
    return bytes(first) + packet[size : size + 16] + bytes(2) + packet[size + 18 : end]


def write(sock, path, start, ours):
    """Until the caller closes its end of our input, and then what is still waiting."""
    kept = skipped = 0
    with open(path, "xb") as file:
        file.write(START)
        print(flush=True)
        while (ready := select.select([sock, sys.stdin], [], [])[0]) != [sys.stdin]:
            if sock not in ready:
                continue
            packet, notes, _, (name, _, kind, *_) = sock.recvmsg(LONGEST, 64)
            if name == "lo" and kind == socket.PACKET_OUTGOING:
                continue  # There each one comes twice.
            seconds, rest = struct.unpack("qq", notes[0][2])
            at = seconds * 10**9 + rest + ahead() - start
            data = head(packet, ours)
            if data is None:
                skipped += 1
                continue
            file.write(struct.pack("<4I", *divmod(at, 10**9), len(data), int.from_bytes(packet[2:4], "big")) + data)
            kept += 1
        file.flush()
        os.fsync(file.fileno())
    _, lost = struct.unpack("II", sock.getsockopt(OF_PACKETS, NUMBERS, 8))
    print(json.dumps(dict(kept=kept, lost=lost, skipped=skipped)))


def read(path):
    """Each packet of the file: when, does the caller send it, the two ports with ours first, its flags, its
    number, the number that it confirms, and how many bytes it carried."""
    data, at, found = path.read_bytes(), len(START), []
    if data[:at] != START:
        raise ValueError("no file of ours")
    try:
        while at < len(data):
            seconds, rest, kept, length = struct.unpack_from("<4I", data, at)
            packet, at = data[at + 16 : at + 16 + kept], at + 16 + kept
            size, ends = (packet[0] & 15) * 4, (packet[12:16], packet[16:20])
            source, target, number, confirms, words, flags = struct.unpack_from(">HHIIBB", packet, size)
            if ends not in ((CALLER, SERVER), (SERVER, CALLER)) or len(packet) != kept:
                raise ValueError("no packet of ours")
            sent = ends[0] == CALLER
            found.append((seconds * 10**9 + rest, sent, (source, target) if sent else (target, source), flags,
                          number, confirms, length - size - (words >> 4) * 4))
    except (struct.error, IndexError):
        raise ValueError("cut off") from None
    return found


if __name__ == "__main__":
    descriptor, where, begin, *mine = sys.argv[1:]
    write(socket.socket(fileno=int(descriptor)), where, int(begin), set(map(int, mine)))
