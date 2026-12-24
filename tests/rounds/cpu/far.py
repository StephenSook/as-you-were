"""The far end of a machine's connection: it calls the machine once, writes down every line that comes with the time
at which it came, and sends the line's number back.

far.py <address> <port> <file>      ends when the connection does
"""
import socket
import sys
import time

address, port, out = sys.argv[1], int(sys.argv[2]), sys.argv[3]
end = time.monotonic() + 120
while True:
    try:
        far = socket.create_connection((address, port), timeout=1)
        break
    except OSError as error:
        if time.monotonic() > end:
            sys.exit(f"the machine does not answer: {error}")
        time.sleep(0.05)
far.settimeout(None)
far.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
rest = b""
with open(out, "wb", buffering=0) as file:
    file.write(b"%d called\n" % time.time_ns())
    try:
        while data := far.recv(65536):
            now = time.time_ns()
            *lines, rest = (rest + data).split(b"\n")
            for line in lines:
                file.write(b"%d %s\n" % (now, line))
                far.sendall(line.split()[0].removeprefix(b"n=") + b"\n")
        file.write(b"%d ended\n" % time.time_ns())
    except OSError as error:
        file.write(b"%d ended: %s\n" % (time.time_ns(), str(error).encode()))
