# SPDX-License-Identifier: Apache-2.0
# Runs in the machine, as its only program. Whoever connects sends numbers, one in a line, and each gets one line back:
#
#   <count> <the number asked> <boot id> <start of this program> <s since the machine started> <looks at the memory> <wrong pages>
#
# Whoever sends the word "listen" instead has nothing more to say. It gets such a line every 100 ms, with the count of these lines in
# both first places, until it sends "stop". Then the last line is "stopped". So on that connection the machine is the one that speaks.
# Before a line is sent it stands in FILE on the machine's own disk, and the disk has said that it is written. Those for the listener
# have "say" before them there. The file is never read here and never written anew. A start of this program adds a line of its own to
# it, so a second one shows.
# Beside that the program holds 64 MiB that never change and 16 MiB in which one page after another changes all the time, and every
# few seconds it looks at all of it. What it finds wrong is counted and stays counted.
import hashlib
import os
import secrets
import select
import socket
import sys
import threading
import time

FILE, PORT = sys.argv[1], int(sys.argv[2])
PLANT = len(sys.argv) > 3 and sys.argv[3] == "plant"  # One byte of this memory is changed after the second look, to see that a look finds it.
MIB, PAGE, STILL = 1 << 20, 4096, 64
BUSY, EVERY, SAYS = 16 * MIB // PAGE, 5, 0.1
boot, run = open("/proc/sys/kernel/random/boot_id").read().strip(), secrets.token_hex(8)
count, looked, one = 0, (0, 0), threading.Lock()


def up():
    return time.clock_gettime(time.CLOCK_BOOTTIME)


def memory():
    """What each page has to hold is noted apart from it."""
    global looked
    still = [bytearray(os.urandom(MIB)) for _ in range(STILL)]
    sums = [hashlib.sha256(piece).digest() for piece in still]
    busy, numbers, turn, due = bytearray(BUSY * PAGE), [0] * BUSY, 0, 0.0
    while True:
        for _ in range(64):
            turn += 1
            at = turn * 7 % BUSY
            numbers[at] = turn
            busy[at * PAGE:at * PAGE + 8] = busy[at * PAGE + PAGE - 8:at * PAGE + PAGE] = turn.to_bytes(8, "little")
        time.sleep(0.01)
        if up() < due:
            continue
        due = up() + EVERY
        wrong = sum(hashlib.sha256(piece).digest() != had for piece, had in zip(still, sums))
        for at in range(BUSY):
            want = numbers[at].to_bytes(8, "little")
            wrong += busy[at * PAGE:at * PAGE + 8] != want or busy[at * PAGE + PAGE - 8:at * PAGE + PAGE] != want
        looked = (looked[0] + 1, looked[1] + wrong)
        if PLANT and looked[0] == 2:
            still[7][4711] ^= 1


def talk(connection):
    global count
    connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    with connection, connection.makefile("rb") as asks:
        for ask in asks:
            if ask == b"listen\n":
                return speak(connection)
            with one:
                count += 1
                line = f"{count} {int(ask)} {boot} {run} {up():.3f} {looked[0]} {looked[1]}\n".encode()
                os.write(file, line)
                os.fdatasync(file)
                connection.sendall(line)


def speak(connection):
    said = 0
    while not select.select([connection], [], [], SAYS)[0]:
        said += 1
        line = f"{said} {said} {boot} {run} {up():.3f} {looked[0]} {looked[1]}\n".encode()
        with one:
            os.write(file, b"say " + line)
            os.fdatasync(file)
        connection.sendall(line)
    if connection.recv(64) == b"stop\n":
        connection.sendall(b"stopped\n")
        connection.recv(64)  # The caller closes it.


file = os.open(FILE, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
os.write(file, f"start {boot} {run} {os.getpid()}\n".encode())
os.fsync(file)
os.sync()
threading.Thread(target=memory, daemon=True).start()
door = socket.create_server(("0.0.0.0", PORT))
while True:
    threading.Thread(target=talk, args=(door.accept()[0],), daemon=True).start()
