"""The far ends of a machine's connections, on another computer than the machine's server.

  outside.py <public address> <TCP port> <HTTP port or 0> <UDP port> <device> <folder>

Opens ten connections (five on which both ends speak, five on which only this one asks) and one on which nothing is said
between the beginning and the end. Port 8080 here is nginx, which keeps one connection to the HTTP port. Prints `ready`, waits
until the UDP echo is silent for half a second and then there again, and goes on for some seconds. One question to nginx is asked while the
echo is silent, so it is on its way during the crash. told.json has what each
connection saw, packets.jsonl every TCP and ICMP packet of these connections. Times are CLOCK_MONOTONIC of this computer."""
import errno
import http.client
import json
import socket
import struct
import sys
import threading
import time
from pathlib import Path

SILENT_FOR, QUESTION_AFTER = 0.5, 0.15
# The shortest wait before a repeat, in ms, of the five far ends whose machine speaks by itself. 200 is Linux's own. The others stand
# for callers further away: play.sh makes a table of routes with each number, and the mark of the connection chooses it.
SHORTEST = [200, 200, 300, 350, 400]
WEB_AFTER, SILENT_ASKS_AFTER, END_AFTER = 1.0, 3.0, 5.0
now = time.monotonic


def note(connection):
    """What the socket keeps for whoever asks. To ask takes it away."""
    code = connection.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR)
    return errno.errorcode.get(code, code) if code else 0


class End:
    def __init__(self, kind, where, shortest=200):
        self.kind, self.error, self.lives, self.waits, self.wrong = kind, None, set(), [], 0
        self.connection = socket.socket()
        if shortest != 200:
            self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_MARK, shortest)
        self.connection.settimeout(20)
        self.connection.connect(where)
        self.connection.settimeout(None)
        self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.port, self.rest, self.asked, self.stop = self.connection.getsockname()[1], b"", 0, False
        self.sent = []
        self.connection.sendall(b"both\n" if kind == "both" else b"asks\n")

    def wait(self):
        """How long Linux would wait now before it repeats, in ms."""
        return struct.unpack_from("I", self.connection.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, 104), 8)[0] // 1000

    def lines(self):
        while b"\n" not in self.rest:
            more = self.connection.recv(65536)
            if not more:
                raise ConnectionError("the machine ended it")
            self.rest += more
        *whole, self.rest = self.rest.split(b"\n")
        return whole

    def ask(self):
        self.asked += 1
        begin = now()
        self.connection.sendall(b"%d\n" % self.asked)
        (line,) = self.lines()
        number, life = line.split()
        self.lives.add(life.decode())
        self.wrong += int(number) != self.asked
        self.waits.append((begin, now()))

    def safely(self, what):
        try:
            what()
        except (OSError, ValueError) as error:
            self.error = self.error or f"{type(error).__name__}: {error} at {now():.3f}"

    def asks(self):
        while not self.stop:
            self.ask()
            time.sleep(0.05)

    def speaks(self):
        while not self.stop:
            self.sent.append(now())
            self.connection.sendall(b"%d\n" % len(self.sent))
            time.sleep(0.1)

    def hears(self):
        own = confirmed = 0
        while not self.stop:
            for line in self.lines():
                number, heard, wrong, life = line.split()
                own += 1
                self.wrong += int(number) != own or int(wrong) != 0
                self.lives.add(life.decode())
                while confirmed < int(heard):
                    self.waits.append((self.sent[confirmed], now()))
                    confirmed += 1

    def start(self):
        for what in {"both": [self.speaks, self.hears], "asks": [self.asks], "silent": []}[self.kind]:
            threading.Thread(target=self.safely, args=(what,), daemon=True).start()


class Echo:
    """Says when the server is dead and when a machine on it is there again, with 10 ms between two questions."""

    def __init__(self, where):
        self.way = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.way.connect(where)
        self.way.settimeout(0.01)
        self.last = self.dead = self.back = None

    def run(self):
        number = 0
        while True:
            number += 1
            sent = now()
            try:
                self.way.send(b"%d" % number)
                self.way.recv(100)
                if self.last and now() - self.last > SILENT_FOR and not self.back:
                    self.dead, self.back = self.last, now()
                self.last = now()
            except OSError:
                pass
            time.sleep(max(0, sent + 0.01 - now()))


def packets(device, address, found):
    ears = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(3))
    ears.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 24)
    ears.bind((device, 0))
    server = socket.inet_aton(address)
    while True:
        frame = ears.recv(300)
        at, packet = now(), frame[14:]
        if frame[12:14] != b"\x08\x00" or len(packet) < 28 or server not in (packet[12:16], packet[16:20]):
            continue
        rest, comes = packet[(packet[0] & 15) * 4:], packet[12:16] == server
        length = struct.unpack("!H", packet[2:4])[0]
        if packet[9] == 1:
            inner = rest[8:]
            ports = struct.unpack("!HHI", inner[(inner[0] & 15) * 4:][:8]) if len(inner) >= 28 else None
            found.append({"at": at, "comes": comes, "icmp": [rest[0], rest[1]], "quotes": ports})
        elif packet[9] == 6:
            source, target, own, other, offset, flags = struct.unpack("!HHIIBB", rest[:14])
            size = length - (packet[0] & 15) * 4 - (offset >> 4) * 4
            found.append({"at": at, "comes": comes, "port": target if comes else source, "seq": own, "ack": other,
                          "flags": flags, "size": size, "id": struct.unpack("!H", packet[4:6])[0]})


def web():
    """One question to nginx, over a connection of its own: how long, the answer, or what went wrong."""
    begin = now()
    try:
        way = http.client.HTTPConnection("127.0.0.1", 8080, timeout=30)
        way.request("GET", "/")
        answer = way.getresponse()
        body = answer.read().decode()
        return {"at": begin, "took": now() - begin, "status": answer.status,
                "body": json.loads(body) if answer.status == 200 else body[:200]}
    except (OSError, ValueError, http.client.HTTPException) as error:
        return {"at": begin, "took": now() - begin, "status": 0, "body": f"{type(error).__name__}: {error}"}


def during(echo, found):
    """Asks nginx when the echo has been silent for a moment, and again when that was only a hiccup."""
    while not found:
        if now() - echo.last < QUESTION_AFTER:
            time.sleep(0.005)
            continue
        one = web()
        time.sleep(0.05)
        if echo.back:
            found.append(one)


def main(address, tcp, http_port, udp, device, folder):
    folder, found = Path(folder), []
    threading.Thread(target=packets, args=(device, address, found), daemon=True).start()
    echo = Echo((address, int(udp)))
    threading.Thread(target=echo.run, daemon=True).start()
    ends = [End(kind, (address, int(tcp)), *more) for shortest in SHORTEST for kind, *more in (["both", shortest], ["asks"])]
    ends.append(End("silent", (address, int(tcp))))
    silent = ends[-1]
    silent.ask()
    for end in ends:
        end.start()
    webs = [web() for _ in range(3)] if int(http_port) else []
    time.sleep(2)
    if not echo.last or any(end.error or not end.waits for end in ends):
        sys.exit(f"not every connection works: {[(end.kind, end.error, len(end.waits)) for end in ends]}")
    waits = {end.port: end.wait() for end in ends}
    asked = []
    asks = threading.Thread(target=during, args=(echo, asked), daemon=True)
    if webs:
        asks.start()
    print("ready", flush=True)
    limit = now() + 240
    while not echo.back:
        if now() > limit:
            sys.exit("the server was never silent, or it did not come back")
        time.sleep(0.005)
    if webs:
        time.sleep(max(0, echo.back + WEB_AFTER - now()))
        asks.join(20) # Two questions at once would be two connections of nginx.
        webs.append(web())
    time.sleep(max(0, echo.back + SILENT_ASKS_AFTER - now()))
    kept = {silent.port: note(silent.connection)}
    threading.Thread(target=silent.safely, args=(silent.ask,), daemon=True).start()
    time.sleep(max(0, echo.back + END_AFTER - now()))
    for end in ends:
        end.stop = True
        kept.setdefault(end.port, note(end.connection))
    told = [{"kind": end.kind, "port": end.port, "error": end.error, "note": kept[end.port], "rto": waits[end.port], "wrong": end.wrong,
             "lives": sorted(end.lives), "count": len(end.waits), "waits": [w for w in list(end.waits) if w[1] > echo.dead]}
            for end in ends]
    with open(folder / "packets.jsonl", "w") as file:
        file.writelines(json.dumps(one) + "\n" for one in list(found) if one["at"] > echo.dead - 1)
    (folder / "told.json").write_text(json.dumps({"dead": echo.dead, "back": echo.back, "ends": told, "web": webs, "during": asked[:1]}))
    print("done", flush=True)


if __name__ == "__main__":
    main(*sys.argv[1:])
