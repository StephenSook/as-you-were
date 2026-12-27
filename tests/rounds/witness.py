"""Both original TCP streams. A later inspection can explain failure but cannot repair it."""
from contextlib import contextmanager
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import select
import socket
import struct
import termios
import threading
import time

if __package__:
    from .bars import limit
    from .packets import Capture, counted, way
    from .work import BLOCK, advance, record, sha
else:
    from bars import limit
    from packets import Capture, counted, way
    from work import BLOCK, advance, record, sha

# What a request gets that is on its way when the server dies: the whole time for a comeback.
RECOVERY = limit("recovery_ms") // 1000  # seconds
# The caller sends its next number within some ms. A server that crashes and is replaced by another
# Linux needs far more than this, so a crash does not fit between an answer and the next request.
REST = limit("rest_ms")
TIMER = limit("timer_ms") * 1_000_000  # ns
ABOUT = ("This is what the caller alone could say, not the verdict of the round. Two judges read all files "
         "and give that. It is in rounds.jsonl beside the folder of the round, or in verdict.json of a packed one.")
CONNECTIONS = limit("connections")
IDENTITY = {"boot", "pid", "start_ticks", "build", "disk", "shell_hash", "ram_hash"}
DIGEST = re.compile("[0-9a-f]{64}")
BOOT = re.compile("[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
REPLY = 2**17  # bytes. The probes of 1024 processors fit.
# The server came back, the recovery time passed, and the original connection gave no answer.
# Did a second connection find the same guest, or nothing at all?
SILENT = ("connection_silent", "guest_silent")
# A guest that started anew knows nothing of the old connections and says so when the caller's Linux
# sends its last bytes once more. The pause before that is as long as all pauses before it, and at most 120 s.
# A test server is back after 25 s, but a real one starts anew in 90 s, and there 60 s were too short.
FAREWELL = 130  # seconds
# After a crash: how long a new connection may take to open, and then the answer on it, before the next try.
KNOCK, REPLIED = 0.3, 2  # seconds
OPEN, CLOSED = 1, 7  # What Linux calls the state of a TCP connection. After a reset it is the second.


def clock():
    return time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)


def now():
    """Seconds, for a wait that has to be as long as the judges measure it. The ordinary clock is set right all the
    time, and by it two minutes can be some milliseconds shorter."""
    return clock() / 10**9


def save(path, data, mode="a", sync=True):
    with path.open(mode) as f:
        f.write(json.dumps(data, separators=(",", ":"), sort_keys=True) + "\n")
        f.flush()
        if sync:
            os.fsync(f.fileno())


def replay(messages):
    chain = messages[0]["session"]
    for count, msg in enumerate(messages, 1):
        if msg["count"] != count or not DIGEST.fullmatch(msg["nonce"]):
            raise ValueError("out_of_order")
        chain = advance(chain, count, msg["nonce"])
    return chain


def connect(target, timeout):
    host, sep, port = target.rpartition(":")
    if not host or not sep:
        raise ValueError("target")
    return socket.create_connection((host, int(port)), timeout)


def unique_fields(items):
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("duplicate_field")
    return result


def held_back(sock):
    """Has less come in than `cut` asks for? Linux keeps that back by itself, but while memory is short it
    gives it out all the same. The end of a connection is never held back."""
    mark = sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVLOWAT)
    if mark <= 1:
        return False
    there, = struct.unpack("i", fcntl.ioctl(sock, termios.FIONREAD, bytes(4)))
    ended = select.poll()
    ended.register(sock, select.POLLRDHUP)
    return there < mark and not ended.poll(0)


def packet(sock, deadline, over=None, buf=None):
    """One line. What was heard of it stays in `buf`, also when the rest does not come."""
    # A drip feed must not renew the timeout.
    buf = bytearray() if buf is None else buf
    while len(buf) < REPLY:
        remaining = deadline - now()
        if remaining <= 0 or over and over.is_set():
            raise TimeoutError
        if held_back(sock):
            time.sleep(min(remaining, 0.2))
            continue
        sock.settimeout(min(remaining, 0.2))
        try:
            b = sock.recv(1)
        except TimeoutError:
            continue
        if not b:
            raise ConnectionError
        if b == b"\n":
            row = json.loads(buf, object_pairs_hook=unique_fields)
            if not isinstance(row, dict) or "error" in row:
                raise Violation("guest_error")
            return row
        buf.extend(b)
    raise Violation("oversized_reply")


def heard(line):
    """For the files. The guest's answer about the word is left out: with it a short word could be
    guessed."""
    if not line:
        return None
    try:
        row = json.loads(line)
        row.pop("word", None)
        return json.dumps(row)
    except (ValueError, TypeError, AttributeError):
        return f"{len(line)} bytes that are no whole line"


class Missing(Exception):
    """Not measured. The name says what."""


class Violation(ValueError):
    """Measured, and not as it has to be. The name says what."""


def validate(row, extra):
    if row.keys() != IDENTITY | {"proof"} | extra:
        raise Violation("guest_fields")
    for k, v in row.items():
        if k in {"pid", "start_ticks", "clock", "count", "cpus", "starts"}:
            ok = type(v) is int and v > 0
        elif k == "op":
            ok = v in ("work", "arm", "pulse", "challenge", "finish")
        else:
            ok = isinstance(v, str) and (BOOT if k == "boot" else DIGEST).fullmatch(v)
        if not ok:
            raise Violation("guest_fields")


def processors(devices, previous=None, cpus=None):
    """Each one of its own: it ran again, and a timer that was bound to it started and fired."""
    counts, timers = devices.get("cpus"), devices.get("timers")
    if (not isinstance(counts, dict) or not counts
            or any(not k.isdecimal() or type(n) is not int for k, n in counts.items())):
        raise Missing("missing_processors")
    if cpus and set(counts) != {str(i) for i in range(cpus)} or (
            previous and counts.keys() != previous["cpus"].keys()):
        raise Violation("processors_changed")
    if any(n <= (previous["cpus"][k] if previous else 0) for k, n in counts.items()):
        raise Violation("processor_stalled")
    if (not isinstance(timers, dict) or timers.keys() != counts.keys()
            or any(not isinstance(t, list) or [type(n) for n in t] != [int, int] for t in timers.values())):
        raise Missing("missing_timers")
    if any(fired - start < TIMER or previous and start <= previous["timers"][k][1]
           for k, (start, fired) in timers.items()):
        raise Violation("timer_stalled")


def there(found, written):
    """What the guest found on its disk, against what its file has to be with the numbers up to there in it."""
    if not isinstance(found, list) or [type(k) for k in found] != [int, str]:
        raise Missing("missing_disk")
    if found != written:
        raise Violation("disk_lost_writes")


def disk(devices, chain, written=None):
    """`written` are the numbers that have to be there, as the caller worked them out."""
    kept, new = devices.get("kept"), devices.get("readback")
    if not isinstance(kept, list) or [type(k) for k in kept] != [int, str] or not isinstance(new, str):
        raise Missing("missing_disk")
    if new != sha(record(chain)):
        raise Violation("disk_readback")
    if written is not None and kept != [len(written) * BLOCK, sha(b"".join(map(record, written)))]:
        raise Violation("disk_lost_writes")


def progress(devices, chain, previous=None, *, written=None, cpus=None, starts=None):
    if not isinstance(devices, dict):
        raise Missing("missing_devices")
    processors(devices, previous, cpus)
    disk(devices, chain, written)
    if type(devices.get("starts")) is not int:
        raise Missing("missing_starts")
    if starts and devices["starts"] != starts:
        raise Violation("machine_started_again")
    if not isinstance(devices.get("console"), str):
        raise Missing("missing_console")
    if devices["console"] != "witness-" + chain:
        raise Violation("console_stalled")


def counters(sock, salt):
    """What this computer's Linux knows of a connection. The addresses of its two ends stay out of the
    files: `ends` is only good to see whether they are the same as before."""
    raw = sock.getsockopt(socket.IPPROTO_TCP, socket.TCP_INFO, 256)
    if len(raw) < 144:
        raise Missing("missing_tcp")
    state, (unread,), (resent,) = raw[0], struct.unpack_from("I", raw, 52), struct.unpack_from("I", raw, 100)
    acked, received, segs_out, segs_in = struct.unpack_from("QQII", raw, 120)
    try:
        ends = sha(salt + repr((sock.getsockname(), sock.getpeername())).encode())
    except OSError:
        ends = None  # It is closed.
    return dict(state=state, socket=os.fstat(sock.fileno()).st_ino, ends=ends, acked=acked, received=received,
                resent=resent, segs_out=segs_out, segs_in=segs_in, unread_ms=unread)


def handshake(sock, mode, session, deadline, word=None, port=None, numbers=None):
    """Only `tell` carries the word, as a hash. All others learn whether the guest has it already.
    `numbers`: the session of an earlier connection, to look what the disk has of it."""
    hello = dict(mode=mode, session=session, port=port, numbers=numbers)
    if mode == "tell":
        hello["word"] = word
    sock.sendall(json.dumps(hello).encode() + b"\n")
    row = packet(sock, deadline)
    if mode == "inspect":
        devices = row.pop("devices", None)
        progress(devices, session)
    validate(row, {"verifier", "word", "cpus", "starts"})
    verifier = row.pop("verifier")
    if row.pop("proof") != sha((verifier + session).encode()):
        raise Violation("shell_challenge")
    row["word_ok"] = knows(row.pop("word"), word, session)
    if mode == "inspect":
        row.update(devices=devices, challenge=session)
    return row, verifier


def knows(answer, word, challenge):
    # The answer itself is kept out of every file: with it a short word could be guessed.
    return None if word is None else answer == sha((word + challenge).encode())


def tell(target, word, timeout=15):
    """Give the guest a word, once in its life. A guest that has another one keeps that."""
    with connect(target, timeout) as sock:
        row, _ = handshake(sock, "tell", secrets.token_hex(32), now() + timeout,
                           sha(word.encode()))
    if not row["word_ok"]:
        raise Violation("wrong_word")


def inspect(target, timeout=15, word=None, numbers=None):
    word = word and sha(word.encode())
    end = now() + timeout
    for _ in range(60):
        left = end - now()
        if left <= 0:
            break
        try:
            with connect(target, min(left, 2)) as sock:
                return handshake(sock, "inspect", secrets.token_hex(32), end, word, numbers=numbers)[0]
        except OSError:
            time.sleep(0.15)
    raise TimeoutError("inspection")


def fresh_pulse(arm_sent_ms, listened_ms, arm, pulse):
    # Did the guest speak after we began to listen? A mark may be set before its event, so a
    # mark is no proof; whoever listens has the event behind them. The arm could not reach the
    # guest before we sent it. The 1 is for the rounding of both our stamps. A guest clock that
    # stood still can only weaken this evidence.
    return pulse["clock"] - arm["clock"] > (listened_ms + 1 - arm_sent_ms) * 1_000_000


def guest_spoke(records, over_ms):
    """Did the guest speak on its own after the event was over? A crash is over when another Linux
    was there: the old one can still answer after its last line. Any other event of the caller is
    over when it turns to the guest again."""
    return any(fresh_pulse(records[i-1][0]["t_ms"], over_ms, records[i-1][1], records[i][1])
               for i in range(1, len(records)) if records[i][1]["op"] == "pulse")


def waiting(m):
    """What waits for the answer to this number: a `request` of ours, or a `guest_line` that the guest had
    been asked for before, with nothing of ours under way."""
    return "guest_line" if m["op"] == "pulse" else "request"


def meeting(asked, answered, ordered, seen, back, ended):
    """How long the request waited that met the crash, the whole silence around it, what it was, and its
    place among the requests. None: nothing shows that one met it.

    From the order to crash the caller has to ask at once each time, or the stop of the machine can lie
    between two requests. It may pause again after a long wait that lasted past the old Linux' last
    line, `seen`: that Linux ends within a moment of it. Else it has to ask on until the next Linux is
    there, `back`. What it asks after that goes to the next Linux and met nothing. `answered` are the times
    of the answers. A request without one waited until the connections were given up, `ended`."""
    longest, met = (0, 0, None, None), False
    for n, m in enumerate(asked[1:], 1):
        before, sent, after = answered[n-1], m["t_ms"], answered[n] if n < len(answered) else ended
        if after <= ordered:
            continue
        paused = sent - before > REST
        if paused and not met:
            return None
        if back is not None and sent >= back:
            break
        if not paused:
            longest = max(longest, (after - sent, after - before, waiting(m), n), key=lambda wait: wait[:2])
        met |= after > seen and after - sent > REST
    return longest if longest[0] > REST else None


class Witness:
    @classmethod
    def open(cls, target: str, output: Path, *, first="caller", timeout=120, console=None, cpus=None,
             word=None):
        """`cpus`: how many processors the machine was made with, if the caller knows."""
        if first not in ("caller", "guest") or timeout <= 0:
            raise ValueError("first or timeout")
        self = cls()
        self.path = Path(output)
        self.path.mkdir(parents=True, exist_ok=False)
        self.first, self.timeout = first, timeout
        self.session = self.chain = secrets.token_hex(32)
        self.count = self.last_clock = self.events = 0
        self.boundary = False
        self.broken = None
        self.sent = self.waited = 0
        self.halves = {}
        self.salt = secrets.token_bytes(32)
        self.bytes = {name: dict(sent=0, read=0) for name in ("from_caller", "from_guest")}
        self.noted = set()  # The files that `close` has to bring to the disk.
        self.wait = 200
        self.lock = threading.Lock()
        self.enough, self.over = threading.Event(), threading.Event()
        self.new = None
        here, there = way(target)
        self.sock = self.original = socket.socket()
        self.reverse = self.peer = self.wire = self.linux = self.kept = None
        self.console, self.word = console, word and sha(word.encode())
        self.written = []  # What was confirmed to us, worked out from what we asked.
        self.file = sha256()  # The guest's file with these numbers.
        self.probes = []
        self.start = clock()
        self.records = []
        self.steps = []
        try:
            with socket.create_server((here, 0)) as listener:
                self.sock.bind((here, 0))
                self.linux = counted()
                self.wire = Capture(self.path / "packets.pcap", self.start, here,
                                    [sock.getsockname()[1] for sock in (self.sock, listener)])
                self.sock.settimeout(min(timeout, 5))
                self.sock.connect(there)
                end = now() + timeout
                self.identity, self.verifier = handshake(
                    self.sock, "open", self.session, end, self.word, listener.getsockname()[1])
                about = {k: self.identity.pop(k) for k in ("cpus", "starts", "word_ok")}
                self.cpus, self.starts = about["cpus"], about["starts"]
                if about["word_ok"] is False:
                    raise Violation("wrong_word")
                if cpus and cpus != self.cpus:
                    raise Violation("processors_changed")
                listener.settimeout(max(0.001, end - now()))
                self.reverse, _ = listener.accept()
                self.peer = self.reverse
            self.mark("open", dict(**self.identity, session=self.session, first=first,
                                   streams=CONNECTIONS, **about))
            self.count_tcp()
            self.exchange("work")
            self.exchange("arm" if first == "guest" else "work")
            self.before = dict(**self.identity, last_count=self.count, chain=self.chain)
            return self
        except BaseException:
            self.close()
            raise

    def count_tcp(self):
        """What was asked and answered up to here, as TCP saw it."""
        self.note("tcp.jsonl", dict(count=len(self.records), t_ms=self.elapsed(), **{
            name: dict(self.bytes[name], **counters(sock, self.salt))
            for name, sock in (("from_caller", self.sock), ("from_guest", self.reverse))}))

    def note(self, name, row):
        """The caller asks without a pause and does not wait for its own disk. `close` does, in the end."""
        save(self.path / name, row, sync=False)
        self.noted.add(name)

    def elapsed(self):
        return (clock() - self.start) // 1_000_000

    def mark(self, event: str, data: dict):
        if event == "boundary":
            if self.boundary:
                raise ValueError("duplicate_boundary")
            self.boundary = True
        with self.lock:
            self.events += 1
            row = dict(t_ms=self.elapsed(), server=data.get("server", 0),
                 step=event, count=self.count or None, text=event, file="events.jsonl",
                 line=self.events, kind="witness", data=data)
            save(self.path / "events.jsonl", row)
            self.steps.append(row)

    @contextmanager
    def traffic(self):
        """Numbered requests in a thread of their own while the caller ends the server.
        It lives for as long as a request is on its way. `enough` says that the next Linux was there:
        one more turn has to go through after it. `over` gives up on the one that is on its way:
        only for a second look that showed a new start."""
        talk = threading.Thread(target=self.talk, daemon=True)
        talk.start()
        try:
            yield talk
            self.enough.set()
        except BaseException:
            self.over.set()
            raise
        finally:
            talk.join()

    def talk(self):
        reason = "answered"
        self.wait = 20  # A guest that speaks seldom leaves gaps in which a crash meets silence.
        try:
            while True:
                last = self.enough.is_set()
                for op in ("pulse", "arm") if self.first == "guest" else ("work",):
                    self.exchange(op, RECOVERY)
                if last:
                    break
        except TimeoutError as exc:
            reason = "new_start" if self.over.is_set() else type(exc).__name__
        except (OSError, ValueError, Missing) as exc:
            reason = type(exc).__name__
        self.mark("traffic_stopped", dict(reason=reason))

    def come_new(self, target):
        """The crash was seen. From now on a new connection is asked for too, beside the two old ones."""
        self.new = threading.Thread(target=self.knock, args=(target,), daemon=True)
        self.new.start()

    def knock(self, target):
        """How soon after a crash does a new connection get an answer of the guest? This is only measured. The answer
        costs the guest one look at its secrets, and it writes nothing for it."""
        # The old Linux ends within a moment of its last line. Until then it could still answer.
        self.over.wait(REST / 1000)
        end, tries, last = now() + RECOVERY, 0, False
        while not last:
            last = self.over.is_set() or now() > end  # Then once more, and no more after that.
            tries, began = tries + 1, self.elapsed()
            try:
                with connect(target, KNOCK) as sock:
                    row, _ = handshake(sock, "look", secrets.token_hex(32), now() + REPLIED, self.word)
            except (OSError, ValueError):
                self.over.wait(0.05)
                continue
            self.mark("new_connection", dict(began_ms=began, answered_ms=self.elapsed(), tries=tries, boot=row["boot"],
                                             word_ok=row["word_ok"]))
            return

    def exchange(self, op, timeout=None):
        """A request that got no right answer ends the witness: nothing is asked again."""
        if self.broken:
            raise self.broken
        try:
            self.ask(op, timeout or self.patience())
        except (OSError, ValueError, Missing) as exc:
            self.broken = exc
            self.waited = self.elapsed() - self.sent
            self.keep_halves()
            self.count_tcp()
            raise

    def keep_halves(self):
        """An answer that came through on one connection only, or that is wrong in its form."""
        try:
            # On the second connection it can lie there unread.
            if (self.halves and not self.halves["from_guest"] and not held_back(self.reverse)
                    and select.select([self.reverse], [], [], 0)[0]):
                self.halves["from_guest"] += self.reverse.recv(REPLY).split(b"\n")[0]
        except OSError:
            pass
        if any(self.halves.values()):
            self.mark("unfinished", dict(count=self.count + 1, **{
                name: heard(line) for name, line in self.halves.items()}))

    def farewell(self):
        """How do the old connections end, now that the guest is another one?"""
        for sock in (self.sock, self.reverse):
            for option, value in ((socket.SO_KEEPALIVE, 1), (socket.TCP_KEEPIDLE, 1), (socket.TCP_KEEPINTVL, 1),
                                  (socket.TCP_KEEPCNT, 100)):
                sock.setsockopt(socket.SOL_SOCKET if option == socket.SO_KEEPALIVE else socket.IPPROTO_TCP,
                                option, value)
        end = now() + FAREWELL
        while now() < end and any(counters(sock, b"")["state"] == OPEN
                                             for sock in (self.sock, self.reverse)):
            time.sleep(0.1)
        self.count_tcp()

    def patience(self):
        silenced = any(e["step"] == "silenced" for e in self.steps)
        return self.timeout if self.crash()[0] is None and not silenced else RECOVERY

    def ask(self, op, timeout):
        if self.sock is not self.original or self.reverse is not self.peer:
            raise Violation("reconnected")
        count = self.count + 1
        nonce = self.pulse if op == "pulse" else secrets.token_hex(32)
        msg = dict(op=op, count=count, nonce=nonce)
        if op == "arm":
            msg["wait_ms"] = self.wait
        chain = advance(self.chain, count, nonce)
        caller = dict(**msg, session=self.session, sender="guest" if op == "pulse" else "caller",
                      expected_proof=sha((self.verifier + chain).encode()))
        out = [] if op == "pulse" else [("from_caller", self.sock, json.dumps(msg).encode() + b"\n"),
                                        ("from_guest", self.reverse, bytes.fromhex(nonce))]
        self.sent = caller["t_ms"] = self.elapsed()
        end = now() + timeout
        try:
            for name, sock, data in out:
                sock.settimeout(timeout)
                sock.sendall(data)
                self.bytes[name]["sent"] += len(data)
        finally:
            self.note("caller.jsonl", caller)  # Not before it, or a slow disk would lie between the two.
        self.halves = dict(from_caller=bytearray(), from_guest=bytearray())
        answer = packet(self.sock, end, self.over, self.halves["from_caller"])
        reverse = packet(self.reverse, end, self.over, self.halves["from_guest"])
        if reverse != {"chain": chain, "count": count} or type(reverse["count"]) is not int:
            raise Violation("reverse_sequence")
        probe = count == 1 or op == "challenge"
        devices = answer.pop("devices", None) if probe else None
        found = answer.pop("found", None)
        validate(answer, {"clock", "count", "op", "chain", "word"})
        proof_ok = answer["proof"] == caller["expected_proof"]
        word_ok = knows(answer.pop("word"), self.word, chain)
        observed = dict(**answer, found=found, t_ms=self.elapsed(), proof_ok=proof_ok, word_ok=word_ok,
                        reverse=reverse["chain"])
        if probe:
            observed["devices"] = devices
        self.note("guest.jsonl", observed)
        for name, line in self.halves.items():
            self.bytes[name]["read"] += len(line) + 1
        self.halves = {}  # From here on the whole answer is in the files.
        self.records.append((caller, observed))
        if op != "finish":  # The guest ends its side right after that one.
            self.count_tcp()
        for key in sorted(IDENTITY):
            if answer[key] != self.identity[key]:
                raise Violation("guest_restarted" if key == "boot" else "identity_changed")
        if answer["count"] != count or answer["op"] != op:
            raise Violation("out_of_order")
        if answer["clock"] <= self.last_clock:
            raise Violation("clock_not_advancing")
        if answer["chain"] != chain or not proof_ok:
            raise Violation("chain_or_challenge")
        if word_ok is False:
            raise Violation("wrong_word")
        self.chain, self.count, self.last_clock = chain, count, answer["clock"]
        before = [len(self.written) * BLOCK, self.file.hexdigest()]
        self.written.append(chain)
        self.file.update(record(chain))
        there(found, before)
        if probe:
            progress(devices, chain, self.probes[0] if self.probes else None,
                     written=self.written, cpus=self.cpus, starts=self.starts)
            self.probes.append(devices)
            if self.console:
                self.listen(devices["console"])
        if op == "arm":
            self.pulse = sha(bytes.fromhex(nonce))

    def listen(self, line):
        """The guest says that it printed this line. Did the other end of its serial port show it?"""
        printed = self.console(line)
        if printed is False:
            raise Violation("console_stalled")
        if printed is not True:
            raise Missing("missing_console")
        with (self.path / "guest-console.log").open("a") as f:
            f.write(line + "\n")
            f.flush()
            os.fsync(f.fileno())

    def crash(self):
        """When it was asked for, when it was seen, and when another Linux was there, on the caller's
        clock."""
        steps = {e["step"]: e for e in self.steps}
        panic = steps.get("panic", {"data": {}})
        return (panic["data"].get("asked_ms") or steps.get("dispatch", {}).get("t_ms"),
                panic["data"].get("seen_ms", panic.get("t_ms")), steps.get("kernel_changed", {}).get("t_ms"))

    def cut(self):
        """From now on both connections are silent for the caller: its own Linux keeps back what comes
        in on them until there are megabytes of it, and the guest sends far less. The guest and every
        new connection stay as they are. A socket filter that drops everything would do the same, but
        a newer Linux lets only CAP_NET_ADMIN put one on a TCP socket, and a caller needs no rights."""
        for sock in (self.original, self.peer):
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_RCVLOWAT, 1 << 30)
            if sock.getsockopt(socket.SOL_SOCKET, socket.SO_RCVLOWAT) < 1 << 20:
                raise RuntimeError("this Linux does not keep back enough")

    def complete(self):
        for name, expected in (("caller.jsonl", [pair[0] for pair in self.records]),
                               ("guest.jsonl", [pair[1] for pair in self.records]),
                               ("events.jsonl", self.steps)):
            try:
                raw = (self.path / name).read_text()
                if not raw.endswith("\n"):
                    return False
                lines = raw.splitlines()
                if [json.loads(s, object_pairs_hook=unique_fields) for s in lines] != expected:
                    return False
            except (ValueError, OSError):
                return False
        return True

    def close(self):
        if self.new:
            self.over.set()
            self.new.join()
            self.new = None
        for name in self.noted:
            with (self.path / name).open("rb") as f:
                os.fsync(f.fileno())
        self.noted = set()
        if self.wire:  # Before the connections end, so the file has no end that is only ours.
            self.kept, self.wire = self.wire.stop(), None
            self.linux = dict(before=self.linux, after=counted())
        self.original.close()
        if self.peer is not None:
            self.peer.close()
        self.verifier = None

    def check(self, *, diagnostic=None, recovery=False) -> dict:
        result = dict(verdict="INCOMPLETE", reason="missing_boundary")
        try:
            if self.broken:
                raise self.broken
            if self.boundary:
                turn = len(self.records)
                # Whoever speaks first after the event: a word of the guest's own has to come. The one that
                # it was asked for before can be older than our listening, so one is always asked for here.
                for op in (["pulse"] if self.first == "guest" else []) + ["arm", "pulse", "challenge", "finish"]:
                    self.exchange(op)
                for stream in (self.sock, self.reverse):
                    stream.shutdown(socket.SHUT_WR)
                    stream.settimeout(self.patience())
                    if stream.recv(1):
                        raise Violation("extra_reply")
                back = self.crash()[2]
                if not guest_spoke(self.records, self.records[turn][0]["t_ms"] if back is None else back):
                    raise Missing("unproven_pulse")
                result = dict(**self.identity, first_count=self.before["last_count"] + 1,
                              last_count=self.count, chain=self.chain,
                              console=[d["console"] for d in self.probes] if self.console else [],
                              verdict="PASS", reason="continuous")
        except Missing as exc:
            result = dict(verdict="INCOMPLETE", reason=str(exc))
        except TimeoutError:
            result = dict(verdict="INCOMPLETE", reason="missing_reply")
        except (ConnectionError, OSError):
            result = dict(verdict="FAIL", reason="original_connection_lost")
        except ValueError as exc:
            reason = str(exc)
            result = dict(verdict="FAIL", reason=reason if re.fullmatch("[a-z_]+", reason)
                          else "malformed_reply")
        finally:
            if self.broken and isinstance(diagnostic, dict) and diagnostic["boot"] != self.identity["boot"]:
                self.farewell()
            verifier = self.verifier
            self.close()
        if result["verdict"] == "PASS" and not self.complete():
            result = dict(verdict="INCOMPLETE", reason="missing_transcript")
        # Both connections are closed, so the verifier opens nothing any more. With it anybody can
        # work out each proof again.
        stream = {"result": result["reason"], "count": self.count, "verifier": verifier,
                  "packets": self.kept, "linux": self.linux}
        silent = False
        if result["reason"] == "missing_reply":
            stream["waited_ms"] = self.waited
            silent = (self.waited >= RECOVERY * 1000
                      and any(e["step"] in ("kernel_changed", "silenced") for e in self.steps))
        self.mark("stream", stream)
        if silent:
            result = dict(verdict="FAIL", reason="connection_silent")
        if callable(diagnostic):
            try:
                diagnostic = diagnostic()
            except (OSError, ValueError, Missing) as exc:
                diagnostic = None
                self.mark("no_inspection", {"reason": type(exc).__name__})
                if silent:
                    result["reason"] = "guest_silent"
                elif result["verdict"] != "FAIL":
                    result = dict(verdict="INCOMPLETE", reason="missing_inspection")
        if diagnostic is not None:
            self.mark("inspection", diagnostic)
            if diagnostic["boot"] != self.identity["boot"]:
                result.update(verdict="FAIL", reason="guest_restarted")
            elif any(diagnostic[k] != self.identity[k] for k in IDENTITY):
                result.update(verdict="FAIL", reason="identity_changed")
        if result["verdict"] == "PASS" and any(
                row["data"].get("case") in ("restart", "stopped", "cut") for row in self.steps):
            result.update(verdict="INCOMPLETE", reason="event_not_observed")
        recovery |= any(e["step"] in ("dispatch", "panic", "kernel_changed")
                        or e["data"].get("case") == "panic" for e in self.steps)
        if recovery and result["verdict"] == "PASS":
            asked, seen, back = self.crash()
            met = None not in (asked, seen) and meeting(
                [m for m, _ in self.records], [a["t_ms"] for _, a in self.records], asked, seen, back, None)
            result.update(verdict="INCOMPLETE", reason="recovery_checks_pending" if met
                          else "no_request_met_the_crash")
        close = dict(result, about=ABOUT)
        self.mark("close", close)
        save(self.path / "verdict.json", close, "x")
        return result
