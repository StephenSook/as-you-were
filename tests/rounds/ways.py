"""Which connections of a machine go on after its server's Linux crashed: both ends of them, and who has to speak first.

  ways.py machine <the caller's address>
      the machine's own program. Port 8082 (TCP) and port 8081 (UDP) have to be public.
  ways.py caller <public address> <public TCP port> <public UDP port>
      outside. Reads `hurry` a second before the crash, `crash` right before it and `end` after it, and prints what both
      ends say of each connection.
  ways.py judge <in|out> <what the caller printed> <what the machine printed on its console>
      `in` are the connections that the caller opened, `out` those that the machine opened to the outside.
  ways.py fact <name> <commit> <result folder>...
      the numbers for results/facts.json, counted anew from what both ends said in these rounds.

On each TCP connection only one side says something, a number every 100 ms (every 10 ms on those that are held from the
start), so that after the crash it is known who has to be the first there. New connections are opened all the time and the
last ones before the crash are kept, so some were made in its last milliseconds. On UDP each question comes from a port of
its own. It is answered after 20 ms, so that answers are under way when the server dies, and again every second.
"""

import contextlib
import itertools
import json
import os
import queue
import re
import selectors
import socket
import statistics
import sys
import threading
import time
from pathlib import Path

CALLER = {"tcp": 9396, "udp": 9397}
MACHINE = {"tcp": 8082, "udp": 8081}
# How many of the newest connections of each kind are kept, and to how many of them the other side may still have to say
# something. One thread opens all of a kind, without a wait for the one before: with a thread for each, every one of them
# waits for the others, and none opens anything in the last milliseconds.
NEWEST = 24
WAITING = 8
# Between two of them, before `hurry` and from then on.
PAUSE, HURRY = 0.02, 0.002
# How many ask on UDP, one question after the other, and how many of its own each of them keeps.
ASKERS, ASKED = 12, 2
# A server that says nothing for so long, after it was told to crash, is dead.
SILENT = 0.5
# And one that is heard again after so long had crashed. That is how the machine finds out, and then it asks no more. It has
# to be shorter than any crash takes: else the machine forgets what it asked before, and asks one that answers no more.
CRASHED = 1
SHORTLY = 0.005
# Linux' TCP_RTO_MAX, and some time for what comes then.
LONGEST_PAUSE = 130


class End:
    """This side's end of a TCP connection. The name says who opened it, which one it is, and who speaks."""

    def __init__(self, connection, name=None):
        connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.connection, self.name = connection, name
        # Until it is open there is no time here.
        self.opened, self.heard_at = None, None
        self.said = self.heard = 0
        self.ready, self.rest, self.wrong = threading.Event(), b"", None
        self.longest = 0.0

    def number(self, number):
        now = time.monotonic()
        self.longest = max(self.longest, now - (self.heard_at or now))
        self.heard_at = now
        self.heard += 1
        if number != self.heard:
            self.wrong = self.wrong or f"number {number} came where {self.heard} had to"


class Question:
    def __init__(self, way):
        self.way, self.asked = way, time.monotonic()
        self.answered, self.answered_at = threading.Event(), None
        self.again_at, self.after_the_crash = None, False


class Side:
    """What both sides do. `opens` is `in` for the caller and `out` for the machine."""

    def __init__(self, me, opens, own, far):
        self.me, self.opens, self.far = me, opens, far
        self.ends, self.questions, self.askers = {}, {}, {}
        self.failed = []
        self.last_sign, self.pause, self.dead, self.back, self.quiet = 0.0, PAUSE, None, None, False
        self.crashed = self.begun = False
        self.door = socket.create_server(("0.0.0.0", own["tcp"]), backlog=1024)
        self.answers = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.answers.bind(("0.0.0.0", own["udp"]))
        self.owed = queue.SimpleQueue()
        self.ears = selectors.DefaultSelector()

    def start(self):
        works = [(self.take,), (self.hear,), (self.speak,), (self.answer,), (self.answer_late,), (self.answer_again,)]
        for speaker in ("machine", "caller"):
            works.append((self.hold, speaker))
            works.append((self.open_new, speaker))
        works += [(self.ask, asker) for asker in range(ASKERS)]
        for what, *words in works:
            threading.Thread(target=what, args=words, daemon=True).start()

    def sign(self):
        """Something was heard. After a long silence that means the server had crashed."""
        now = time.monotonic()
        self.crashed = self.crashed or (self.last_sign > 0 and now - self.last_sign > CRASHED)
        self.last_sign = now

    # TCP.

    def take(self):
        while True:
            connection = self.door.accept()[0]
            self.sign()
            end = End(connection)
            end.opened = self.last_sign
            self.ears.register(connection, selectors.EVENT_READ, end)

    def open(self, name):
        """Begins to open it. `hear` goes on with it when the other side has answered."""
        connection = socket.socket()
        connection.setblocking(False)
        end = self.ends[name] = End(connection, name)
        connection.connect_ex(self.far["tcp"])
        self.ears.register(connection, selectors.EVENT_WRITE, end)
        return end

    def is_open(self, end):
        if why := end.connection.getsockopt(socket.SOL_SOCKET, socket.SO_ERROR):
            self.ears.unregister(end.connection)
            del self.ends[end.name]
            end.connection.close()
            end.wrong = os.strerror(why)
            # Before the first one the other side may not be there yet.
            self.failed += [end.wrong] if self.begun else []
            return
        self.sign()
        end.connection.setblocking(True)
        end.connection.sendall(end.name.encode() + b"\n")
        end.opened = self.last_sign
        self.ears.modify(end.connection, selectors.EVENT_READ, end)

    def hold(self, speaker):
        while True:
            end = self.open(f"{self.opens}-held-{speaker}")
            while not end.ready.wait(0.2):
                if end.wrong:
                    break
            else:
                return

    def open_new(self, speaker):
        mine = []
        for number in itertools.count():
            time.sleep(self.pause)
            # The other side answers none of them once the server was dead: what is there then has to stay.
            while not self.dead and sum(not end.ready.is_set() for end in mine) >= WAITING:
                time.sleep(0.001)
                mine = [end for end in mine if end.opened or not end.wrong]
            if self.dead:
                return
            mine.append(self.open(f"{self.opens}-{number}-{speaker}"))
            ready = [end for end in mine if end.ready.is_set()]
            for old in ready[:-NEWEST]:
                mine.remove(old)
                del self.ends[old.name]
                with contextlib.suppress(OSError):
                    old.connection.sendall(b"bye\n")

    def speak(self):
        for tick in itertools.count():
            time.sleep(0.01)
            self.say(tick)

    def say(self, tick):
        for name, end in list(self.ends.items()):
            due = tick % 10 == 0 or "-held-" in name
            # One that is not open yet has not said its name, and that has to come first.
            if self.quiet or not end.opened or not name.endswith(self.me) or not due:
                continue
            try:
                end.connection.sendall(b"%d\n" % (end.said + 1))
                end.said += 1
            except OSError as error:
                end.wrong = end.wrong or f"while it spoke: {error}"

    def hear(self):
        while True:
            for key, _ in self.ears.select(1):
                if isinstance(key.data, Question):
                    self.hear_answer(key.data)
                    continue
                end = key.data
                if not end.opened:
                    self.is_open(end)
                    continue
                try:
                    data = end.connection.recv(65536, socket.MSG_DONTWAIT)
                    why = "the other side closed it"
                except BlockingIOError:
                    continue
                except OSError as error:
                    data, why = b"", str(error)
                if data:
                    self.sign()
                    *lines, end.rest = (end.rest + data).split(b"\n")
                    if all(self.line(end, line.decode()) for line in lines):
                        continue
                self.ears.unregister(end.connection)
                if self.ends.get(end.name) is end:
                    end.wrong = end.wrong or why
                elif end.name != "report":
                    end.connection.close()

    def line(self, end, line):
        """False when the connection is over."""
        if end.name is None:
            end.name = line
            if line in ("report", "end"):
                end.name = "report"
                threading.Thread(target=self.report_to, args=(end.connection, line == "end"), daemon=True).start()
                return False
            self.ends[line] = end
            if not self.dead:
                with contextlib.suppress(OSError):
                    end.connection.sendall(b"ok %f\n" % self.pause)
        elif line.startswith("ok "):
            self.pause = float(line[3:]) if self.me == "machine" else self.pause
            self.begun = True
            end.ready.set()
        elif line == "bye":
            self.ends.pop(end.name, None)
            return False
        else:
            end.number(int(line))
        return True

    # UDP.

    def ask(self, asker):
        mine = []
        for number in itertools.count():
            if self.crashed or self.dead:
                return
            name = f"{self.opens}-{asker}.{number}"
            way = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            way.connect(self.far["udp"])
            question = self.questions[name] = Question(way)
            self.ears.register(way, selectors.EVENT_READ, question)
            with contextlib.suppress(OSError):
                way.send(name.encode())
            while not question.answered.wait(1):
                heard = self.last_sign
                if self.crashed or self.dead:
                    return
                # While others hear something it is lost, as any datagram may be, or the other side is not there yet.
                # While nothing at all is heard the server is dead, with this answer under way.
                if not heard or time.monotonic() - heard < SILENT:
                    self.forget(name)
                    break
            else:
                mine.append(name)
            time.sleep(self.pause)
            for old in mine[:-ASKED] if not (self.crashed or self.dead) else []:
                mine.remove(old)
                self.forget(old)

    def forget(self, name):
        way = self.questions.pop(name).way
        self.ears.unregister(way)
        way.close()

    def hear_answer(self, question):
        try:
            word, *rest = question.way.recv(200, socket.MSG_DONTWAIT).decode().split()
        except OSError:
            return
        self.sign()
        if word == "now":
            question.answered_at = self.last_sign
            question.answered.set()
        else:
            question.again_at = self.last_sign
            question.after_the_crash = rest == ["after"]

    def answer(self):
        while True:
            name, who = self.answers.recvfrom(200)
            self.sign()
            self.askers[name.decode()] = who
            for old in list(self.askers)[: -2 * ASKERS * ASKED]:
                del self.askers[old]
            if not self.dead:
                self.owed.put((time.monotonic() + 0.02, who))

    def answer_late(self):
        while True:
            due, who = self.owed.get()
            time.sleep(max(0, due - time.monotonic()))
            self.say_to(who, b"now")

    def answer_again(self):
        while True:
            time.sleep(1)
            for who in list(self.askers.values()):
                self.say_to(who, b"again after" if self.back else b"again before")

    def say_to(self, who, what):
        with contextlib.suppress(OSError):
            self.answers.sendto(what, who)

    def told(self):
        return {
            "connections": {
                name: {
                    "said": end.said,
                    "heard": end.heard,
                    "wrong": end.wrong,
                    "opened": end.opened,
                    "longest_silence_s": round(end.longest, 3),
                }
                for name, end in list(self.ends.items())
                if end.opened
            },
            "questions": {
                name: {
                    "asked": one.asked,
                    "answered_at": one.answered_at,
                    "again_at": one.again_at,
                    "after_the_crash": one.after_the_crash,
                }
                for name, one in list(self.questions.items())
            },
            "asked_here": list(self.askers),
            "failed": self.failed
            + [f"{name} is not open yet" for name, end in list(self.ends.items()) if not end.opened],
        }


class Machine(Side):
    def __init__(self, far):
        super().__init__("machine", "out", MACHINE, {what: (far, port) for what, port in CALLER.items()})
        self.beats = dict.fromkeys(sorted(os.sched_getaffinity(0)), 0)
        for processor in self.beats:
            threading.Thread(target=self.beat, args=(processor,), daemon=True).start()

    def beat(self, processor):
        """Counts by the timer of this processor."""
        os.sched_setaffinity(0, {processor})
        while True:
            time.sleep(0.01)
            self.beats[processor] += 1

    def report_to(self, connection, last):
        """What this side knows, and whether the machine itself goes on. For the last one both sides are quiet first."""
        self.quiet = last
        time.sleep(3 if last else 0)
        beats = dict(self.beats)
        told = self.told()
        path, block = Path("/root/ways"), os.urandom(4096)
        with path.open("wb") as file:
            file.write(block)
            file.flush()
            os.fsync(file.fileno())
            os.posix_fadvise(file.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
        time.sleep(1)
        told["machine"] = {
            "boot": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
            "beats_in_a_second": [self.beats[processor] - before for processor, before in beats.items()],
            "disk": path.read_bytes() == block,
        }
        beats = " ".join(map(str, told["machine"]["beats_in_a_second"]))
        print(f"ways: {'after' if last else 'before'} the crash, {beats} beats", flush=True)
        with connection:
            connection.sendall(json.dumps(told).encode())


class Caller(Side):
    def __init__(self, address, tcp, udp):
        super().__init__("caller", "in", CALLER, {"tcp": (address, tcp), "udp": (address, udp)})

    def report(self, order=b"report"):
        with socket.create_connection(self.far["tcp"], 30) as connection:
            connection.sendall(order + b"\n")
            return json.loads(b"".join(iter(lambda: connection.recv(65536), b"")))

    def watch(self):
        """Finds out when the server was heard last, and when again."""
        while time.monotonic() - self.last_sign < SILENT:
            time.sleep(0.01)
        self.dead = self.last_sign
        while self.last_sign == self.dead:
            time.sleep(0.01)
        self.back = self.last_sign


def caller(address, tcp, udp):
    side = Caller(address, tcp, udp)
    side.start()
    print("listens", flush=True)
    begin = time.monotonic()
    while len(side.ends) < 4 * NEWEST:
        if time.monotonic() - begin > 120:
            sys.exit(f"after two minutes there are only {len(side.ends)} connections: {side.failed}")
        time.sleep(0.1)
    before = side.report()["machine"]
    print("ready", flush=True)
    for order in sys.stdin:
        match order.strip():
            case "hurry":
                side.pause = HURRY
            case "crash":
                threading.Thread(target=side.watch, daemon=True).start()
            case "end":
                break
    begin = time.monotonic()
    while not side.back and time.monotonic() - begin < 60:
        time.sleep(0.1)
    if not side.back:
        sys.exit("the server was never silent" if not side.dead else "the server was not heard again")
    # What the caller said into the dead server comes when its TCP says it again, and that can take as long once more.
    silence = side.back - side.dead
    time.sleep(max(0, side.back + 10 + 2 * silence - time.monotonic()))
    side.quiet = True
    machine = side.report(b"end")
    # A piece that was lost with the server its sender says again after ever longer pauses, of up to two minutes.
    begin = time.monotonic()
    while on_their_way({"caller": side.told(), "machine": machine}) and time.monotonic() - begin < LONGEST_PAUSE:
        time.sleep(1)
        machine = side.report(b"end")
    print(
        json.dumps(
            {
                "silence_s": round(silence, 3),
                "heard_last": side.dead,
                "heard_again": side.back,
                "before": before,
                "caller": side.told(),
                "machine": machine,
            }
        ),
        flush=True,
    )


def on_their_way(told):
    """The connections on which more was said than heard, and that nobody ended."""
    ends = [told[side]["connections"] for side in ("caller", "machine")]
    return [
        name
        for name in ends[0].keys() & ends[1].keys()
        if not any(end[name]["wrong"] for end in ends)
        and any(one[name]["said"] > other[name]["heard"] for one, other in (ends, ends[::-1]))
    ]


def give_up(died):
    """A side of which one thread died hears or says less than there is, and that would look like the server's fault."""
    threading.__excepthook__(died)
    os._exit(1)


def clock(ends):
    """How far the machine's clock is before the caller's: both know when a connection was opened."""
    machine, caller = ends["machine"], ends["caller"]
    return statistics.median(
        [machine[name]["opened"] - caller[name]["opened"] for name in machine.keys() & caller.keys()] or [0]
    )


def judge(kind, told, printed):
    """Says how many of which connections went on, and gives the reasons against a pass and those against a verdict."""
    ends = {side: told[side]["connections"] for side in ("caller", "machine")}
    opener = "caller" if kind == "in" else "machine"
    dead, back = told["heard_last"], told["heard_again"]
    crash = (dead + back) / 2 + (clock(ends) if kind == "out" else 0)
    early = {name: one for name, one in told[opener]["questions"].items() if one["asked"] < crash}
    # A question that was on its way when the server died is lost, as any datagram may be.
    arrived = told["machine" if kind == "in" else "caller"]["asked_here"]
    asks = {name: one for name, one in early.items() if name in arrived}
    never = len(early) - len(asks)
    wrong, lacks, lines = [], [], []
    for speaker, listener in (("machine", "caller"), ("caller", "machine")):
        names = [name for name in ends[opener] if name.startswith(kind) and name.endswith(speaker)]
        reasons = {}
        for name in names:
            said, heard = ends[speaker].get(name), ends[listener].get(name)
            if not said or not heard:
                reasons[name] = f"the {listener if said else speaker} does not know it"
            elif why := said["wrong"] or heard["wrong"]:
                reasons[name] = why
            elif said["said"] != heard["heard"]:
                reasons[name] = f"{said['said']} numbers said and {heard['heard']} heard"
            elif said["said"] < 20:
                reasons[name] = f"only {said['said']} numbers were said"
        # The caller's clock counts: it lives through the crash.
        ages = {name: dead - ends["caller"][name]["opened"] for name in names if name in ends["caller"]}
        last = [name for name, age in ages.items() if 0 <= age < SHORTLY]
        held = [name for name in names if "-held-" in name]
        before = [name for name in names if ages.get(name, 0) >= 0]
        went_on = lambda some, bad=reasons: f"{sum(name not in bad for name in some)} of {len(some)}"
        lines.append(
            f"{kind}, the {speaker} speaks first: {went_on(before)} went on, of these held from the start {went_on(held)}, "
            f"opened in the last {SHORTLY * 1000:.0f} ms {went_on(last)}; "
            f"opened after it {went_on([name for name in names if name not in before])}"
        )
        wrong += [f"{name}: {why}" for name, why in reasons.items()]
        lacks += [
            f"{kind}, the {speaker} speaks first: none {what}"
            for what, some in (("held", held), ("opened in the last milliseconds", last))
            if not some
        ]
    late = [
        name
        for name, one in asks.items()
        if not (one["after_the_crash"] if kind == "out" else (one["again_at"] or 0) > back)
    ]
    # One that the caller was to give is lost with the server that was to hand it on. The machine gives its own later.
    under_way = [
        name
        for name, one in asks.items()
        if not one["answered_at"] or (kind == "in" and one["asked"] < dead and one["answered_at"] >= back)
    ]
    lines.append(
        f"{kind}, UDP: {len(asks) - len(late)} of {len(asks)} questions of before were answered after the crash, "
        f"{len(under_way)} of them had their first answer under way when the server died, "
        f"{never} more never arrived"
    )
    wrong += [f"{name}: no answer after the crash" for name in late]
    lacks += [f"{kind}, UDP: no answer was under way"] if not under_way else []
    wrong += [f"{kind}: a connection could not be opened: {why}" for why in told[opener]["failed"]]
    before, after = told["before"], told["machine"]["machine"]
    if before["boot"] != after["boot"]:
        wrong.append("the machine started anew")
    if min(after["beats_in_a_second"]) < 20 or len(after["beats_in_a_second"]) != len(before["beats_in_a_second"]):
        wrong.append(f"the machine's processors count {after['beats_in_a_second']} in a second")
    if not after["disk"]:
        wrong.append("the machine's disk does not give back what was written")
    lacks += [
        f"the console does not show what the machine printed {when} the crash"
        for when in ("before", "after")
        if f"ways: {when} the crash, " not in printed
    ]
    return lines, wrong, lacks


def judged(kind, folder):
    told = json.loads((folder / "told.json").read_text().splitlines()[-1])
    lines, wrong, lacks = judge(kind, told, (folder / "machine.txt").read_text(errors="replace"))
    return (
        told,
        [[int(some) for pair in re.findall(r"(\d+) of (\d+)", line) for some in pair] for line in lines],
        wrong + lacks,
    )


def facts(name, commit, folders):
    rounds = {kind: [judged(kind, Path(folder)) for folder in folders] for kind in ("in", "out")}
    silences = [told["silence_s"] for told, _, _ in rounds["in"]]
    passed = sum(not one[2] and not other[2] for one, other in zip(rounds["in"], rounds["out"], strict=True))
    found = [("rounds", passed, "crashes after which every connection went on, both ways", len(folders), None)]
    for kind, opened in (("in", "callers opened through a public port"), ("out", "the machine opened to the outside")):
        tcp = [line for _, counts, _ in rounds[kind] for line in counts[:2]]
        udp = [counts[2] for _, counts, _ in rounds[kind]]
        for what, unit, lines, at in (
            ("", f"connections that {opened} before the crash and that went on with every number", tcp, 0),
            ("-late", f"connections that {opened} in the last 5 ms before the crash and that went on", tcp, 4),
            ("-udp", f"questions on UDP ways that {opened} before the crash, answered after it", udp, 0),
        ):
            found.append(
                (kind + what, sum(line[at] for line in lines), unit, sum(line[at + 1] for line in lines), None)
            )
    shortest, middle, longest = min(silences), statistics.median(silences), max(silences)
    found.append(("silence", middle, "s in which the caller heard nothing", len(silences), longest))
    found.append(("silence-shortest", shortest, "s in which the caller heard nothing", len(silences), None))
    return [
        {
            "id": f"network-{name}-{what}",
            "value": value,
            "unit": unit,
            "n": n,
            "worst": worst,
            "commit": commit,
            "run": "tests/rounds/port.sh 2",
        }
        for what, value, unit, n, worst in found
    ]


def main(words):
    threading.excepthook = give_up
    match words:
        case ["machine", far]:
            Machine(far).start()
            threading.Event().wait()
        case ["caller", address, tcp, udp]:
            caller(address, int(tcp), int(udp))
        case ["judge", "in" | "out" as kind, path, console]:
            told = json.loads(Path(path).read_text().splitlines()[-1])
            lines, wrong, lacks = judge(kind, told, Path(console).read_text(errors="replace"))
            print(*lines, f"the caller heard nothing for {told['silence_s']} s", sep="\n")
            for reason in (wrong + lacks)[:20]:
                print(f"  {reason}")
            verdict = "FAIL" if wrong else "INCOMPLETE" if lacks else "PASS"
            print(f"{verdict} ({len(wrong)} wrong, {len(lacks)} not measured)")
            sys.exit({"PASS": 0, "FAIL": 1, "INCOMPLETE": 2}[verdict])
        case ["fact", name, commit, *folders] if folders:
            for fact in facts(name, commit, folders):
                print("FACT", json.dumps(fact))
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
