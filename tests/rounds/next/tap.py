#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""A frame waits in the tap that a monitor opened before its machine runs, and it goes when that monitor ends: a machine
that starts new under the same address never gets it. Needs root, and makes its tap in a network namespace of its own.

    tap.py            exit code 0 when both are so
    tap.py --control  the first monitor goes on running, and then the frame has to be found: exit code 1"""
import ctypes
import fcntl
import os
import select
import signal
import socket
import struct
import subprocess
import sys

NAME = "raise-tap"
TUNSETIFF, TUNSETPERSIST = 0x400454CA, 0x400454CB
TAP, NO_PI, VNET_HDR, MULTI_QUEUE = 0x2, 0x1000, 0x4000, 0x100
CLONE_NEWNET = 0x40000000
FRAME = b"\xff" * 6 + b"\x02\0\0\0\0\1" + b"\x88\xb5" + b"to the machine that was" + bytes(40)


def queue(flags):
    tap = os.open("/dev/net/tun", os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC)
    fcntl.ioctl(tap, TUNSETIFF, struct.pack("16sH22x", NAME.encode(), TAP | NO_PI | VNET_HDR | flags))
    return tap


def frames(tap):
    """What waits in this queue, without what the kernel itself sends on a new device."""
    found = 0
    while select.select([tap], [], [], 0.2)[0]:
        found += FRAME[14:37] in os.read(tap, 65536)
    return found


def main(control):
    if ctypes.CDLL(None, use_errno=True).unshare(CLONE_NEWNET):
        raise OSError(ctypes.get_errno(), "a network namespace")
    maker = queue(MULTI_QUEUE)
    fcntl.ioctl(maker, TUNSETPERSIST, 1)
    os.close(maker)
    subprocess.run(["ip", "link", "set", NAME, "up"], check=True)

    here, there = socket.socketpair()
    monitor = os.fork()
    if monitor == 0:
        here.close()
        tap = queue(MULTI_QUEUE)
        there.send(b"open")
        there.recv(1)
        # Only to say that the frame lies in this queue: it is not taken out.
        there.send(b"yes" if select.select([tap], [], [], 1)[0] else b"no")
        if control:
            there.send(str(frames(tap)).encode())
        signal.pause()
    there.close()
    here.recv(4)
    wire = socket.socket(socket.AF_PACKET, socket.SOCK_RAW)
    wire.bind((NAME, 0))
    wire.send(FRAME)
    here.send(b"?")
    waits = here.recv(3) == b"yes"
    seen = int(here.recv(8)) if control else 0
    os.kill(monitor, signal.SIGKILL)
    os.waitpid(monitor, 0)
    after = frames(queue(MULTI_QUEUE))
    print(f"a frame waits in the queue of the first monitor: {waits}, read by it: {seen}, by the next one: {after}")
    return 0 if waits and seen + after == 0 else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:] == ["--control"]))
