"""The machine's own program. Port 8082 (TCP) is for the connections of outside.py, 8083 (TCP) speaks HTTP, 8081 (UDP) echoes.

The first line on a connection to 8082 says what this end does:
  both     says a number every 100 ms, with how many of the caller's numbers have come in order
  asks     says nothing that it was not asked for: each number is answered with the number and this program's word
Every answer has the word that this program made up when it began, so a machine that was started anew is found out."""
import json
import os
import socket
import threading
import time

LIFE = os.urandom(8).hex()


def lines(connection):
    rest = b""
    while True:
        more = connection.recv(65536)
        if not more:
            return
        *whole, rest = (rest + more).split(b"\n")
        yield from whole


class Both:
    def __init__(self, connection):
        self.connection, self.heard, self.wrong = connection, 0, 0

    def speak(self):
        own = 0
        while True:
            own += 1
            self.connection.sendall(f"{own} {self.heard} {self.wrong} {LIFE}\n".encode())
            time.sleep(0.1)

    def hear(self, said):
        for number in said:
            self.heard += 1
            if int(number) != self.heard:
                self.wrong += 1


def serve(connection):
    connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    said = lines(connection)
    if next(said, b"") == b"both":
        both = Both(connection)
        threading.Thread(target=both.speak, daemon=True).start()
        both.hear(said)
        return
    for number in said:
        connection.sendall(number + b" " + LIFE.encode() + b"\n")


def web(connection):
    connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    port, asked, rest = connection.getpeername()[1], 0, b""
    while more := connection.recv(65536):
        rest += more
        while b"\r\n\r\n" in rest:
            _, rest = rest.split(b"\r\n\r\n", 1)
            asked += 1
            body = json.dumps({"life": LIFE, "port": port, "asked": asked}).encode()
            head = f"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n"
            connection.sendall(head.encode() + body)


def door(port, what):
    listening = socket.create_server(("0.0.0.0", port), backlog=64)
    while True:
        threading.Thread(target=what, args=(listening.accept()[0],), daemon=True).start()


def echo():
    way = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    way.bind(("0.0.0.0", 8081))
    while True:
        said, who = way.recvfrom(100)
        way.sendto(said, who)


threading.Thread(target=door, args=(8082, serve), daemon=True).start()
threading.Thread(target=door, args=(8083, web), daemon=True).start()
print("the machine's word is", LIFE, flush=True)
echo()
