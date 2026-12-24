# Runs in the machine. TCP 8080: a line "k" is answered with the number of lines of the kernel's log that say
# "timed out"; any other line with the count of such lines so far. UDP 8081: each datagram is sent back as it came,
# but "clock?" is answered with the machine's two clocks in nanoseconds: the time of day and the one that only goes on,
# and "chatter on" makes the program write lines to its output without end (they leave over vsock) until "chatter off".
# A datagram that begins with "T" comes back with the machine's clock that only goes on, in nanoseconds, after it.
# A TCP line "bulk N" is answered with N MiB of bytes, as fast as the connection takes them. "answer N" is
# answered with N bytes, and the connection goes on. "tso N" sets net.ipv4.tcp_min_tso_segs of this machine to N
# and answers what stood there and what stands there now.
import os
import socket
import threading
import time

count = 0
chatter = threading.Event()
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
        if data == b"clock?":
            data = b"clock %d %d" % (time.time_ns(), time.monotonic_ns())
        elif data[:1] == b"T":
            data += b" %d" % time.monotonic_ns()
        elif data == b"chatter on":
            chatter.set()
        elif data == b"chatter off":
            chatter.clear()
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
            if line.startswith("bulk "):
                f.flush()
                piece = b"\xa5" * (1 << 16)
                for _ in range(int(line.split()[1]) * 16):
                    connection.sendall(piece)
                continue
            if line.startswith("answer "):
                # One answer of that many bytes, and then the next line is waited for.
                f.flush()
                connection.sendall(b"\xa5" * int(line.split()[1]))
                continue
            if line.startswith("tso "):
                # The least number of segments that this machine's Linux sends as one: what stood, what stands.
                where = "/proc/sys/net/ipv4/tcp_min_tso_segs"
                try:
                    with open(where, encoding="ascii") as setting:
                        stood = setting.read().strip()
                    with open(where, "w", encoding="ascii") as setting:
                        setting.write(line.split()[1])
                    with open(where, encoding="ascii") as setting:
                        f.write(f"{stood} {setting.read().strip()}\n")
                except OSError as error:
                    f.write(f"- {error.strerror}\n")
                f.flush()
                continue
            if line.strip() == "k":
                f.write(f"{kernel_said('timed out')}\n")
            else:
                count += 1
                f.write(f"{count}\n")
            f.flush()


def talk_to_itself():
    line = 0
    while True:
        chatter.wait()
        line += 1
        print(f"chatter {line:09d} " + "x" * 180, flush=True)
        time.sleep(0.0005)


threading.Thread(target=talk_to_itself, daemon=True).start()
threading.Thread(target=echo, daemon=True).start()
door = socket.create_server(("0.0.0.0", 8080))
while True:
    threading.Thread(target=talk, args=(door.accept()[0],), daemon=True).start()
