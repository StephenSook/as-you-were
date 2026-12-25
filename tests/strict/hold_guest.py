# Runs in the machine. TCP 8080: a line "k" is answered with the number of lines of the kernel's log that say
# "timed out"; any other line with the count of such lines so far. UDP 8081: each datagram is sent back as it came,
# but "clock?" is answered with the machine's two clocks in nanoseconds: the time of day and the one that only goes on,
# and "chatter on" makes the program write lines to its output without end (they leave over vsock) until "chatter off".
# "queues on" makes it read, four times a second, the byte limit of each send queue of its card and what is under way
# in it, and keep the lines; "queues? <n>" is answered with line n of them, or with "end". The reading makes no frame.
import glob
import os
import socket
import threading
import time

count = 0
chatter = threading.Event()
queues = []
udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
for option in (32, 33):  # SO_SNDBUFFORCE, SO_RCVBUFFORCE: room for a burst of a thousand datagrams
    try:
        udp.setsockopt(socket.SOL_SOCKET, option, 16 << 20)
    except OSError:
        pass
udp.bind(("0.0.0.0", 8081))


def read(path):
    try:
        with open(path, encoding="ascii") as f:
            return f.read().strip()
    except OSError:
        return "none"


def look_at_queues():
    while len(queues) < 4000:
        said = [
            f"{queue.rsplit('/', 1)[1]} limit {read(queue + '/byte_queue_limits/limit')} inflight {read(queue + '/byte_queue_limits/inflight')}"
            for queue in sorted(glob.glob("/sys/class/net/eth0/queues/tx-*"))
        ]
        queues.append(f"{time.time_ns() // 1000000} {'; '.join(said) or 'no send queue found'}")
        time.sleep(0.25)


def echo():
    while True:
        data, who = udp.recvfrom(2048)
        if data == b"clock?":
            data = b"clock %d %d" % (time.time_ns(), time.monotonic_ns())
        elif data == b"chatter on":
            chatter.set()
        elif data == b"chatter off":
            chatter.clear()
        elif data == b"queues on":
            if not queues:
                queues.append("Linux " + read("/proc/sys/kernel/osrelease"))
                threading.Thread(target=look_at_queues, daemon=True).start()
        elif data.startswith(b"queues? "):
            try:
                line = int(data[8:])
                data = b"queues %d " % line + (queues[line].encode() if line < len(queues) else b"end")
            except ValueError:
                pass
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
