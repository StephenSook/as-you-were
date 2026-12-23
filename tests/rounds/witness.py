"""Both original TCP streams. A later inspection can explain failure but cannot repair it."""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import secrets
import socket
import threading
import time

if __package__:
    from .work import advance, sha
else:
    from work import advance, sha

# What a request gets that is on its way when the server dies: the whole time for a comeback.
RECOVERY = 120  # seconds
IDENTITY = {"boot", "pid", "start_ticks", "build", "disk", "shell_hash", "ram_hash"}
DIGEST = re.compile("[0-9a-f]{64}")
BOOT = re.compile("[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")
# The server came back, the recovery time passed, and the original connection gave no answer.
# Did a second connection find the same guest, or nothing at all?
SILENT = ("connection_silent", "guest_silent")


def clock():
    return time.clock_gettime_ns(time.CLOCK_MONOTONIC_RAW)


def save(path, data, mode="a"):
    with path.open(mode) as f:
        f.write(json.dumps(data, separators=(",", ":"), sort_keys=True) + "\n")
        f.flush()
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


def packet(sock, deadline, over=None):
    # A drip feed must not renew the timeout.
    buf = bytearray()
    while len(buf) < 2048:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or over and over.is_set():
            raise TimeoutError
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
                raise ValueError("guest_error")
            return row
        buf.extend(b)
    raise ValueError("oversized_reply")


def validate(row, extra):
    if row.keys() != IDENTITY | {"proof"} | extra:
        raise ValueError("guest_fields")
    for k, v in row.items():
        if k in {"pid", "start_ticks", "clock", "count"}:
            ok = type(v) is int and v > 0
        elif k == "op":
            ok = v in ("work", "arm", "pulse", "challenge", "finish")
        else:
            ok = isinstance(v, str) and (BOOT if k == "boot" else DIGEST).fullmatch(v)
        if not ok:
            raise ValueError("guest_fields")


class Missing(Exception):
    pass


def progress(devices, chain, previous=None, *, cpus=None):
    if not isinstance(devices, dict) or set(devices) != {
            "cpus", "timers", "readback", "console", "kernel"}:
        raise Missing("missing_devices")
    counts = devices["cpus"]
    if (not isinstance(counts, dict) or not counts
            or any(not k.isdecimal() or type(n) is not int for k, n in counts.items())
            or (cpus is not None and set(counts) != {str(i) for i in range(cpus)})
            or (previous and counts.keys() != previous["cpus"].keys())):
        raise Missing("missing_processor")
    if any(n <= (previous["cpus"][k] if previous else 0) for k, n in counts.items()):
        raise ValueError("processor_stalled")
    timers = devices["timers"]
    if (not isinstance(timers, dict) or timers.keys() != counts.keys()
            or any(not isinstance(t, list) or [type(n) for n in t] != [int, int] for t in timers.values())):
        raise Missing("missing_timer")
    if any(fired - start < 10_000_000 or previous and start <= previous["timers"][k][1]
           for k, (start, fired) in timers.items()):
        raise ValueError("timer_stalled")
    if devices["readback"] != sha(bytes.fromhex(chain) * 128):
        raise ValueError("disk_readback")
    line = "witness-" + chain
    if devices["console"] != line:
        raise ValueError("console_stalled")
    if cpus and not re.fullmatch(r"6\.18\.66[\w.+-]*", devices["kernel"]):
        raise ValueError("guest_kernel")


def handshake(sock, mode, session, deadline, port=None):
    word = sha(os.environ.get("TRY_WORD", "").encode())
    sock.sendall(json.dumps(dict(mode=mode, session=session, word=word, port=port)).encode() + b"\n")
    row = packet(sock, deadline)
    if mode == "inspect":
        devices = row.pop("devices", None)
        progress(devices, session)
    validate(row, {"verifier"})
    verifier = row.pop("verifier")
    if row.pop("proof") != sha((verifier + session).encode()):
        raise ValueError("shell_challenge")
    if mode == "inspect":
        row.update(devices=devices, challenge=session)
    return row, verifier


def inspect(target, timeout=15):
    end = time.monotonic() + timeout
    for _ in range(60):
        left = end - time.monotonic()
        if left <= 0:
            break
        try:
            with connect(target, min(left, 2)) as sock:
                return handshake(sock, "inspect", secrets.token_hex(32), end)[0]
        except OSError:
            time.sleep(0.15)
    raise TimeoutError("inspection")


def fresh_pulse(arm_sent_ms, listened_ms, arm, pulse):
    # Did the guest speak after we began to listen? A mark may be set before its event, so a
    # mark is no proof; whoever listens has the event behind them. The arm could not reach the
    # guest before we sent it. The 1 is for the rounding of both our stamps. A guest clock that
    # stood still can only weaken this evidence.
    return pulse["clock"] - arm["clock"] > (listened_ms + 1 - arm_sent_ms) * 1_000_000


def guest_spoke(records, seen_ms=None):
    """Did the guest speak on its own after the event? A crash is over when it was seen. Without
    one the caller's own event is over when it begins to listen for the last word."""
    pairs = [(records[i-1], records[i]) for i in range(1, len(records)) if records[i][1]["op"] == "pulse"]
    return any(fresh_pulse(sent["t_ms"], row["t_ms"] if seen_ms is None else seen_ms, arm, pulse)
               for (sent, arm), (row, pulse) in (pairs[-1:] if seen_ms is None else pairs))


def struck(messages, asked_ms, seen_ms):
    """Was a request of ours sent between the order to crash and the sight of it? If not, the
    crash met a silent connection and the round says nothing about running ones."""
    return any(m["sender"] == "caller" and asked_ms < m["t_ms"] <= seen_ms for m in messages)


class Witness:
    @classmethod
    def open(cls, target: str, output: Path, *, first="caller", timeout=120, console=None, cpus=None):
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
        self.wait = 200
        self.lock = threading.Lock()
        self.enough, self.over = threading.Event(), threading.Event()
        self.sock = connect(target, min(timeout, 5))
        self.original = self.sock
        self.reverse = self.peer = None
        self.console, self.cpus = console, cpus
        self.probes = []
        self.start = clock()
        self.records = []
        self.steps = []
        try:
            with socket.create_server((self.sock.getsockname()[0], 0)) as listener:
                end = time.monotonic() + timeout
                self.identity, self.verifier = handshake(
                    self.sock, "open", self.session, end, listener.getsockname()[1])
                listener.settimeout(max(0.001, end - time.monotonic()))
                self.reverse, _ = listener.accept()
                self.peer = self.reverse
            self.mark("open", dict(**self.identity, session=self.session, first=first,
                                   streams=2, cpus=cpus))
            self.exchange("work")
            self.exchange("arm" if first == "guest" else "work")
            self.before = dict(**self.identity, last_count=self.count, chain=self.chain)
            return self
        except BaseException:
            self.close()
            raise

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
        It lives for as long as a request is on its way. `enough` says that the crash was seen:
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
        begun = len(self.records)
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
        # The longest time in which the caller heard nothing, and it may last until now.
        heard = [answer["t_ms"] for _, answer in self.records[begun - 1:]]
        if reason != "answered":
            heard.append(self.elapsed())
        silence = max((b - a for a, b in zip(heard, heard[1:])), default=0)
        self.mark("traffic_stopped", dict(reason=reason, silence_ms=silence))

    def exchange(self, op, timeout=None):
        """A request that got no right answer ends the witness: nothing is asked again."""
        if self.broken:
            raise self.broken
        try:
            self.ask(op, timeout or self.patience())
        except (OSError, ValueError, Missing) as exc:
            self.broken = exc
            self.waited = self.elapsed() - self.sent
            raise

    def patience(self):
        return self.timeout if self.crash()[0] is None else RECOVERY

    def ask(self, op, timeout):
        if self.sock is not self.original or self.reverse is not self.peer:
            raise ValueError("reconnected")
        end = time.monotonic() + timeout
        count = self.count + 1
        nonce = self.pulse if op == "pulse" else secrets.token_hex(32)
        msg = dict(op=op, count=count, nonce=nonce)
        if op == "arm":
            msg["wait_ms"] = self.wait
        caller = dict(**msg, session=self.session, t_ms=self.elapsed(),
                      sender="guest" if op == "pulse" else "caller")
        chain = advance(self.chain, count, nonce)
        caller["expected_proof"] = sha((self.verifier + chain).encode())
        self.sent = caller["t_ms"]
        save(self.path / "caller.jsonl", caller)
        if op != "pulse":
            self.sock.settimeout(timeout)
            self.sock.sendall(json.dumps(msg).encode() + b"\n")
            self.reverse.settimeout(timeout)
            self.reverse.sendall(bytes.fromhex(nonce))
        answer = packet(self.sock, end, self.over)
        reverse = packet(self.reverse, end, self.over)
        if reverse != {"chain": chain, "count": count} or type(reverse["count"]) is not int:
            raise ValueError("reverse_sequence")
        probe = count == 1 or op == "challenge"
        devices = answer.pop("devices", None) if probe else None
        validate(answer, {"clock", "count", "op", "chain"})
        proof_ok = answer["proof"] == caller["expected_proof"]
        observed = dict(**answer, t_ms=self.elapsed(), proof_ok=proof_ok, reverse=reverse["chain"])
        if probe:
            observed["devices"] = devices
        save(self.path / "guest.jsonl", observed)
        self.records.append((caller, observed))
        for key in sorted(IDENTITY):
            if answer[key] != self.identity[key]:
                raise ValueError("guest_restarted" if key == "boot" else key + "_changed")
        if answer["count"] != count or answer["op"] != op:
            raise ValueError("out_of_order")
        if answer["clock"] <= self.last_clock:
            raise ValueError("clock_not_advancing")
        if answer["chain"] != chain or not proof_ok:
            raise ValueError("chain_or_challenge")
        self.chain, self.count, self.last_clock = chain, count, answer["clock"]
        if probe:
            progress(devices, chain, self.probes[0] if self.probes else None, cpus=self.cpus)
            self.probes.append(devices)
        if op == "arm":
            self.pulse = sha(bytes.fromhex(nonce))

    def crash(self):
        """When it was asked for and when it was seen, on the caller's clock."""
        steps = {e["step"]: e for e in self.steps}
        panic = steps.get("panic")
        asked = panic and panic["data"].get("offset_ms") or steps.get("dispatch", {}).get("t_ms")
        return asked, panic and panic["t_ms"]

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
                for op in (["pulse"] if self.first == "guest" else []) + ["challenge", "finish"]:
                    self.exchange(op)
                for stream in (self.sock, self.reverse):
                    stream.shutdown(socket.SHUT_WR)
                    stream.settimeout(self.patience())
                    if stream.recv(1):
                        raise ValueError("extra_reply")
                if self.first == "guest" and not guest_spoke(self.records, self.crash()[1]):
                    raise Missing("unproven_pulse")
                if len(self.probes) != 2:
                    raise Missing("missing_devices")
                if self.console:
                    for probe in self.probes:
                        printed = self.console(probe["console"])
                        if printed is False:
                            raise ValueError("console_stalled")
                        if printed is not True:
                            raise Missing("missing_console")
                elif self.cpus:
                    raise Missing("missing_console")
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
            self.close()
        if result["verdict"] == "PASS" and not self.complete():
            result = dict(verdict="INCOMPLETE", reason="missing_transcript")
        stream = {"result": result["reason"], "count": self.count}
        silent = False
        if result["reason"] == "missing_reply":
            stream["waited_ms"] = self.waited
            silent = (self.waited >= RECOVERY * 1000
                      and any(e["step"] == "kernel_changed" for e in self.steps))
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
                row["data"].get("case") == "restart" for row in self.steps):
            result = dict(verdict="INCOMPLETE", reason="restart_not_observed")
        recovery |= any(e["step"] in ("dispatch", "panic", "kernel_changed")
                        or e["data"].get("case") == "panic" for e in self.steps)
        if recovery and result["verdict"] == "PASS":
            asked, seen = self.crash()
            running = None not in (asked, seen) and struck([m for m, _ in self.records], asked, seen)
            result = dict(verdict="INCOMPLETE", reason="recovery_checks_pending" if running
                          else "no_request_in_crash")
        self.mark("close", result)
        save(self.path / "verdict.json", result, "x")
        return result
