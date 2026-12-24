"""What of the packets between a machine and a caller is lost while virtax opens its network anew.

  anew.py machine <the caller's address>
      in the machine: answers everything, on TCP and UDP, on connections that were opened to it and by it. It goes on by
      itself, because the way it was started by goes through virtax's worker, and ends when the caller is gone
  anew.py caller <public address> <public TCP port> <public UDP port>
      outside: numbers what it sends, every 2 ms on each of four held ways, and opens a new connection every 20 ms, while the
      machine opens one every 20 ms the other way. Each line `phase <name>` that it reads begins a new part of the run,
      `anew` lets the held ways go and opens new ones, and with `end` it prints for each part what was sent, what was lost on
      which way, and the longest silence.
  anew.py judge <what the caller printed> <programs.txt of anew.sh> <worker> [<ingress node>]
      ends with 0 only if every part of the run is there, each with all its ways, and nothing was lost where that is asked

The machine answers in ports 8082 (TCP) and 8081 (UDP). The caller listens on 9396 (TCP, held), 9397 (UDP) and 9398 (TCP,
new ones). A lost packet of TCP is seen as one that a side had to send again although the other had not got it, and a new
connection says by itself whether it had to. The machine greets on the UDP way that it began: where the
public port for that way was forgotten, it is given a new one then, as with every program that says something now and then.
"""

import contextlib
import itertools
import json
import os
import pathlib
import socket
import struct
import sys
import threading
import time

EVERY = 0.002
NEW_EVERY = 0.02
# What a lost first packet costs a connection: Linux sends it again after a second.
LATE = 1.0
HELD = ("tcp_opened_by_the_caller", "tcp_opened_by_the_machine", "udp_begun_by_the_caller", "udp_begun_by_the_machine")
NEW = ("new_ones_by_the_caller", "new_ones_by_the_machine")


def sent_again(connection):
    """How many segments this side had to send again. Linux also does so for one that is only late, and then the other side
    says that it has it twice (tcpi_total_retrans and tcpi_dsack_dups of struct tcp_info)."""
    told = connection.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, 220)
    return struct.unpack_from("I", told, 100)[0] - struct.unpack_from("I", told, 216)[0]


def lines(connection):
    left = b""
    while more := connection.recv(65536):
        *whole, left = (left + more).split(b"\n")
        yield from whole


# In the machine.


def answer_lines(connection):
    connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    for count, line in enumerate(lines(connection), 1):
        connection.sendall(line + b" %d %d\n" % (count, sent_again(connection)))


def answer_datagrams(way):
    count = 0
    while True:
        try:
            data, who = way.recvfrom(2000)
        except ConnectionError:
            continue
        if data != b"hello":
            count += 1
            way.sendto(b"%s %d 0" % (data, count), who)


def open_new_ones(far):
    """Each one tells its number, and how long the one before took and what it had to send again."""
    number, took, again = 0, 0.0, 0
    while True:
        number += 1
        begin = time.monotonic()
        try:
            with socket.create_connection((far, 9398), 10) as connection:
                connection.sendall(b"%d %f %d\n" % (number, took, again))
                connection.recv(10)
                took = time.monotonic() - begin
                time.sleep(max(0.005, NEW_EVERY - took))
                again = sent_again(connection)
        except OSError:
            took = time.monotonic() - begin
            time.sleep(max(0.0, NEW_EVERY - took))


def alone():
    """Lets go of whoever started this program, once it is ready."""
    sys.stdout.flush()
    if os.fork():
        os._exit(0)
    os.setsid()
    nothing = os.open(os.devnull, os.O_RDWR)
    for stream in range(3):
        os.dup2(nothing, stream)


def held_ways(far, held):
    """The two ways that the machine begins, TCP and UDP, until the TCP one ends."""
    over = threading.Event()
    way = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    way.connect((far, 9397))
    way.settimeout(1)

    def greet():
        while not over.wait(0.05):
            with contextlib.suppress(OSError):
                way.send(b"hello")

    def answers():
        count = 0
        while not over.is_set():
            with contextlib.suppress(OSError):
                data = way.recv(2000)
                count += 1
                way.send(b"%s %d 0" % (data, count))

    for work in (greet, answers):
        threading.Thread(target=work, daemon=True).start()
    with contextlib.suppress(OSError):
        answer_lines(held)
    over.set()


def machine(far):
    door = socket.create_server(("0.0.0.0", 8082), backlog=1024)
    inside = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    inside.bind(("0.0.0.0", 8081))
    print("answers", flush=True)
    alone()

    def start(what, *words):
        threading.Thread(target=what, args=words, daemon=True).start()

    def take():
        while True:
            start(answer_lines, door.accept()[0])

    start(take)
    start(answer_datagrams, inside)
    start(open_new_ones, far)
    heard = time.monotonic()
    while time.monotonic() - heard < 60:
        try:
            with socket.create_connection((far, 9396), 2) as held:
                # After `put` nothing knows of this way any more, and the machine is not told. Numbers come all the time.
                held.settimeout(5)
                held_ways(far, held)
                heard = time.monotonic()
        except OSError:
            time.sleep(0.1)
    # The caller is gone.
    os._exit(0)


# Outside.


class Way:
    """One held way on which numbers go to the machine and come back."""

    def __init__(self, way, send, answers, own=lambda: 0):
        self.way, self.send, self.answers, self.own = way, send, answers, own
        self.sent, self.back, self.ended, self.stop = [], [], None, False
        for work in (self.go, self.hear):
            threading.Thread(target=work, daemon=True).start()

    def end(self, why):
        self.ended = self.ended or (time.monotonic(), why)

    def let_go(self):
        self.end("let go")
        with contextlib.suppress(OSError):
            self.way.shutdown(socket.SHUT_RDWR)
        self.way.close()

    def go(self):
        while not self.stop and self.ended is None:
            try:
                self.send(b"%d" % (len(self.sent) + 1))
                self.sent.append(time.monotonic())
            except OSError as error:
                self.end(str(error))
            time.sleep(EVERY)

    def hear(self):
        try:
            for line in self.answers():
                number, count, again = map(int, line.split())
                self.back.append((time.monotonic(), number, count, again + self.own()))
            self.end("the machine closed it")
        except (OSError, ValueError) as error:
            self.end(str(error))

    def told(self, begin, end):
        """The part from `begin` to `end`. Nothing is lost that was only late."""
        numbers = [number for number, at in enumerate(self.sent, 1) if begin <= at < end]
        back = {number for _, number, _, _ in self.back}
        before = [one for one in self.back if one[1] < (numbers or [0])[0]]
        here = [one for one in self.back if numbers and numbers[0] <= one[1] <= numbers[-1]]
        missing = lambda ones: max((number - count for _, number, count, _ in ones), default=0)
        # A side counts what it sends again before it hears that the other has it twice, and then takes it back.
        last = lambda ones: min((one[3] for one in self.back[len(ones) - 1 :]), default=0) if ones else 0
        times = [begin, *(at for at, *_ in self.back if begin <= at < end), end]
        lost = len(set(numbers) - back)
        inward = max(0, missing(before + here) - missing(before))
        return {
            "sent": len(numbers),
            "lost": lost,
            "of_these_on_the_way_in": min(inward, lost),
            "sent_again": max(0, last(before + here) - last(before)),
            "in_order": [one[1] for one in here] == sorted({one[1] for one in here}),
            "longest_silence_ms": round(1000 * max(b - a for a, b in itertools.pairwise(times))),
            "ended": self.ended[1] if self.ended and self.ended[0] < end else None,
        }


def new_ones(opened, begin, end):
    here = [(took, again, error) for at, took, again, error in opened if begin <= at < end]
    return {
        "opened": len(here),
        "failed": sum(error is not None for *_, error in here),
        "late": sum(error is None and took >= LATE for took, _, error in here),
        "sent_again": sum(max(0, again) for _, again, _ in here),
        "slowest_ms": round(1000 * max((took for took, *_ in here), default=0)),
        "why": next((error for *_, error in here if error), None),
    }


def by_numbers(arrived, end):
    """The attempts of the machine, from the numbers that arrived: when, which, how long the one before took, and what that
    one sent again. One that did not arrive is only seen by a later number, so one has to come after `end`."""
    numbers = {number for _, number, _, _ in arrived}
    found, known = [], min(numbers, default=0)
    for now, number, took, again in arrived:
        gone = (missing for missing in range(known, number) if missing not in numbers)
        found += [(now, 0.0, 0, f"number {missing} never came") for missing in gone]
        if number - 1 in numbers:
            found.append((now - took, took, again, None))
        known = max(known, number)
    if not any(now >= end for now, *_ in arrived):
        found.append((end - 1e-6, 0.0, 0, "nothing came after the end, so the last ones are not known"))
    return found


def tcp_way(connection):
    connection.settimeout(None)
    connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
    send = lambda data: connection.sendall(data + b"\n")
    return Way(connection, send, lambda: lines(connection), lambda: sent_again(connection))


def udp_way(way, to=None):
    def answers():
        nonlocal to
        while True:
            try:
                data, who = way.recvfrom(2000)
            except ConnectionError:
                continue
            if data != b"hello":
                yield data
            elif to:
                to = who

    return Way(way, lambda data: way.sendto(data, to) if to else way.send(data), answers)


def held_by(door):
    """The connection that the machine holds now. One from before can still wait at the door."""
    while True:
        held = door.accept()[0]
        held.settimeout(3)
        with contextlib.suppress(OSError):
            held.sendall(b"0\n")
            if held.recv(100):
                return held
        held.close()


def four_ways(address, tcp, udp, door):
    held = held_by(door)
    inward, outward = (socket.socket(socket.AF_INET, socket.SOCK_DGRAM) for _ in range(2))
    inward.connect((address, udp))
    outward.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    outward.bind(("0.0.0.0", 9397))
    outward.settimeout(10)
    _, machine_from = outward.recvfrom(100)
    outward.settimeout(None)
    ways = (
        tcp_way(socket.create_connection((address, tcp), 10)),
        tcp_way(held),
        udp_way(inward),
        udp_way(outward, machine_from),
    )
    return dict(zip(HELD, ways, strict=True))


def caller(address, tcp, udp):
    doors = [socket.create_server(("0.0.0.0", port), backlog=1024) for port in (9396, 9398)]
    print("listens", flush=True)
    doors[0].settimeout(60)
    ways = four_ways(address, tcp, udp, doors[0])
    by_caller, arrived, over = [], [], threading.Event()

    def one(place, begin):
        again, error = 0, None
        try:
            with socket.create_connection((address, tcp), 10) as connection:
                connection.sendall(b"0\n")
                answer = next(lines(connection), None)
                took = time.monotonic() - begin
                if answer:
                    # Time for the other side to say what it has twice.
                    time.sleep(0.05)
                    again = int(answer.split()[2]) + sent_again(connection)
                else:
                    error = "no answer"
        except OSError as failed:
            took, error = time.monotonic() - begin, str(failed)
        by_caller[place] = (begin, took, again, error)

    def open_them():
        while not over.is_set():
            # It counts from its beginning, also if it never ends.
            by_caller.append((time.monotonic(), 0.0, 0, "it has not ended"))
            threading.Thread(target=one, args=(len(by_caller) - 1, by_caller[-1][0]), daemon=True).start()
            time.sleep(NEW_EVERY)

    def take_them():
        while True:
            connection = doors[1].accept()[0]
            now = time.monotonic()
            line = next(lines(connection), None)
            with contextlib.suppress(OSError):
                connection.sendall(b"x")
            connection.close()
            if line:
                number, took, again = line.split()
                arrived.append((now, int(number), float(took), int(again)))

    for work in (open_them, take_them):
        threading.Thread(target=work, daemon=True).start()
    time.sleep(1)
    print("ready", flush=True)
    phases = []
    for line in sys.stdin:
        word, _, name = line.strip().partition(" ")
        if word == "end":
            break
        if word == "anew":
            for way in ways.values():
                way.let_go()
            ways = four_ways(address, tcp, udp, doors[0])
            time.sleep(0.5)
            print("ready", flush=True)
            continue
        phases.append((name, time.monotonic(), ways))
        print(f"phase {name}", flush=True)
    end = time.monotonic()
    over.set()
    for way in ways.values():
        way.stop = True
    # Whatever is only late comes now, also what a side has to send again more than once.
    time.sleep(5)
    by_machine = by_numbers(list(arrived), end)
    told = {}
    for (name, begin, held), (_, until, _) in zip(phases, [*phases[1:], ("", end, {})]):
        told[name] = {
            "seconds": round(until - begin, 1),
            **{which: way.told(begin, until) for which, way in held.items()},
            **{which: new_ones(some, begin, until) for which, some in zip(NEW, (by_caller, by_machine), strict=True)},
        }
    print(json.dumps(told), flush=True)


def lacks(part):
    """Why something was lost in this part of a run, one reason each."""
    found = []
    for name, told in part.items():
        if name == "seconds":
            continue
        if "opened" in told:
            wrong = {"none was opened": not told["opened"]} | {what: told[what] for what in ("failed", "late")}
            wrong["sent again"] = told["sent_again"]
        else:
            wrong = {
                "nothing was sent": not told["sent"],
                "lost": told["lost"],
                "sent again": told["sent_again"],
                "out of order": not told["in_order"],
                "ended": told["ended"],
            }
        found += [f"{name}: {what}: {value}" for what, value in wrong.items() if value]
    return found


def judge(told, programs, servers):
    """One line for each part of a run of anew.sh, and whether all of them are there and as they have to be."""
    wrong = []
    asked = [f"{kind}-{server}" for kind in ("plain", "again") for server in servers]
    if sorted(asked) != sorted(part["phase"] for part in programs):
        wrong.append(f"virtax had to open its network in {asked}, and that is not what programs.txt has")
    # Where the programs are the same as before, virtax has not opened its network, and that phase has shown nothing.
    for part in programs:
        if not part["before"] or not part["after"] or set(part["before"]) & set(part["after"]):
            numbers = f"programs {part['before']}, then {part['after']}"
            wrong.append(f"{part['phase']}: virtax did not open its network anew: {numbers}")
    asked = ["still", *(f"plain-{server}" for server in servers)]
    asked += [f"{kind}-{server}" for server in servers for kind in ("put", "cards", "again")] + ["planted"]
    if list(told) != asked:
        wrong.append(f"the parts had to be {asked}, and they are {list(told)}")
    said = []
    for name, part in told.items():
        found = lacks(part)
        silence = max((way.get("longest_silence_ms", 0) for way in part.values() if isinstance(way, dict)), default=0)
        seconds = part.get("seconds")
        said.append(f"{name}: {seconds} s, longest silence {silence} ms, " + ("; ".join(found) or "nothing lost"))
        if absent := [way for way in HELD + NEW if way not in part]:
            wrong.append(f"{name}: not one word of {', '.join(absent)}")
        kind = name.partition("-")[0]
        blind = [way for way in HELD + NEW if not any(one.startswith(f"{way}: ") for one in found)]
        if kind == "planted" and blind:
            wrong.append(f"{name}: a cut that everything has to feel does not show in {', '.join(blind)}")
        # Neither what `put` does to a network at work is the question, nor what virtax itself does without it.
        if found and kind not in ("planted", "put", "plain"):
            wrong.append(f"{name}: {len(found)} reasons, see above")
    return said, wrong


def judge_files(told, programs, *servers):
    said, wrong = judge(
        json.loads(pathlib.Path(told).read_text()),
        [json.loads(line) for line in pathlib.Path(programs).read_text().splitlines()],
        list(dict.fromkeys(servers)),
    )
    print("\n".join([*said, *wrong, "FAIL" if wrong else "PASS"]))
    sys.exit(bool(wrong))


if __name__ == "__main__":
    match sys.argv[1:]:
        case ["machine", far]:
            machine(far)
        case ["caller", address, tcp, udp]:
            caller(address, int(tcp), int(udp))
        case ["judge", told, programs, *servers] if servers:
            judge_files(told, programs, *servers)
        case _:
            sys.exit(__doc__)
