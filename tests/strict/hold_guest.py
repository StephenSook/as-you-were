# Runs in the machine. TCP 8080: a line "k" is answered with the number of lines of the kernel's log that say
# "timed out"; any other line with the count of such lines so far. UDP 8081: each datagram is sent back as it came.
import os
import socket
import threading

count = 0
udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
for option in (32, 33):  # SO_SNDBUFFORCE, SO_RCVBUFFORCE: room for a burst of a thousand datagrams
    try:
        udp.setsockopt(socket.SOL_SOCKET, option, 16 << 20)
    except OSError:
        pass
udp.bind(("0.0.0.0", 8081))


def echo():
    while True:
        data, who = udp.recvfrom(2048)
        udp.sendto(data, who)


def kernel_said(word):
    said = 0
    try:
        log = os.open("/dev/kmsg", os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return -1
    try:
        while True:
            try:
                said += word in os.read(log, 8192).decode("utf-8", "replace")
            except BlockingIOError:
                return said
            except OSError:
                continue
    finally:
        os.close(log)


def talk(connection):
    global count
    with connection, connection.makefile("rw") as f:
        for line in f:
            if line.strip() == "k":
                f.write(f"{kernel_said('timed out')}\n")
            else:
                count += 1
                f.write(f"{count}\n")
            f.flush()


threading.Thread(target=echo, daemon=True).start()
door = socket.create_server(("0.0.0.0", 8080))
while True:
    threading.Thread(target=talk, args=(door.accept()[0],), daemon=True).start()
