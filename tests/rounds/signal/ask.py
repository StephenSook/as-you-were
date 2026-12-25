"""The caller of signal.sh, on the computer under the server. Always from one port, so all questions are one flow.

ask.py <host> <port> <from port> <file> <first> <last> <seconds between>

asks the questions with these numbers, and writes down each one and each answer. Exit code 1 if there was no answer at all.
"""
import json
import select
import socket
import sys
import time

host, port, own, name, first, last, between = sys.argv[1:]
door = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
door.bind(("0.0.0.0", int(own)))
heard = 0
with open(name, "a", encoding="ascii") as out:
    def write(what, said):
        out.write(json.dumps({"at": time.clock_gettime(time.CLOCK_MONOTONIC_RAW), what: said}) + "\n")
        out.flush()

    for number in range(int(first), int(last) + 1):
        end = time.monotonic() + float(between)
        write("asked", number)
        door.sendto(json.dumps({"q": number}).encode(), (host, int(port)))
        while (left := end - time.monotonic()) > 0:
            if not select.select([door], [], [], left)[0]:
                break
            try:
                write("answer", json.loads(door.recv(4096)))
                heard += 1
            except ConnectionError as error:  # the server says that there is nothing at that port
                write("refused", str(error))
sys.exit(0 if heard else 1)
