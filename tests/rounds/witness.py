"""One TCP stream. A later inspection can explain failure but cannot repair it."""
import json
import os
from pathlib import Path
import re
import secrets
import socket
import time

if __package__:
    from .work import advance, sha
else:
    from work import advance, sha

IDENTITY = {"boot", "pid", "start_ticks", "build", "disk", "shell_hash", "ram_hash"}
DIGEST = re.compile("[0-9a-f]{64}")
BOOT = re.compile("[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}")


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


def packet(sock, deadline):
    # A drip feed must not renew the timeout.
    buf = bytearray()
    for _ in range(2048):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        sock.settimeout(remaining)
        b = sock.recv(1)
        if not b:
            raise ConnectionError
        if b == b"\n":
            row = json.loads(buf)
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


def handshake(sock, mode, session, deadline):
    word = sha(os.environ.get("TRY_WORD", "").encode())
    sock.sendall(json.dumps(dict(mode=mode, session=session, word=word)).encode() + b"\n")
    row = packet(sock, deadline)
    validate(row, {"verifier"})
    verifier = row.pop("verifier")
    if row.pop("proof") != sha((verifier + session).encode()):
        raise ValueError("shell_challenge")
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


class Witness:
    @classmethod
    def open(cls, target: str, output: Path, *, first="caller", timeout=120):
        if first not in ("caller", "guest") or timeout <= 0:
            raise ValueError("first or timeout")
        self = cls()
        self.path = Path(output)
        self.path.mkdir(parents=True, exist_ok=False)
        self.first, self.timeout = first, timeout
        self.session = self.chain = secrets.token_hex(32)
        self.count = self.last_clock = self.events = 0
        self.boundary = False
        self.interrupted = None
        self.sock = connect(target, min(timeout, 5))
        self.original = self.sock
        self.start = clock()
        self.records = []
        self.steps = []
        try:
            self.identity, self.verifier = handshake(
                self.sock, "open", self.session, time.monotonic() + timeout)
            self.mark("open", dict(**self.identity, session=self.session, first=first))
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
        self.events += 1
        row = dict(t_ms=self.elapsed(), server=data.get("server", 0),
             step=event, count=self.count or None, text=event, file="events.jsonl",
             line=self.events, kind="witness", data=data)
        save(self.path / "events.jsonl", row)
        self.steps.append(row)

    def exchange(self, op):
        if self.sock is not self.original:
            raise ValueError("reconnected")
        end = time.monotonic() + self.timeout
        count = self.count + 1
        nonce = self.pulse if op == "pulse" else secrets.token_hex(32)
        msg = dict(op=op, count=count, nonce=nonce)
        caller = dict(**msg, session=self.session, t_ms=self.elapsed(),
                      sender="guest" if op == "pulse" else "caller")
        chain = advance(self.chain, count, nonce)
        caller["expected_proof"] = sha((self.verifier + chain).encode())
        save(self.path / "caller.jsonl", caller)
        try:
            if op != "pulse":
                self.sock.settimeout(self.timeout)
                self.sock.sendall(json.dumps(msg).encode() + b"\n")
            answer = packet(self.sock, end)
        except (TimeoutError, ConnectionError) as exc:
            self.interrupted = type(exc)
            raise
        validate(answer, {"clock", "count", "op", "chain"})
        proof_ok = answer["proof"] == caller["expected_proof"]
        observed = dict(**answer, t_ms=self.elapsed(), proof_ok=proof_ok)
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
        if op == "arm":
            self.pulse = sha(bytes.fromhex(nonce))

    def complete(self):
        for name, expected in (("caller.jsonl", [pair[0] for pair in self.records]),
                               ("guest.jsonl", [pair[1] for pair in self.records]),
                               ("events.jsonl", self.steps)):
            try:
                lines = (self.path / name).read_text().splitlines()
                if [json.loads(s) for s in lines] != expected:
                    return False
            except (ValueError, OSError):
                return False
        return True

    def close(self):
        self.original.close()
        self.verifier = None

    def check(self, *, diagnostic=None, recovery=False) -> dict:
        result = dict(verdict="INCOMPLETE", reason="missing_boundary")
        try:
            if self.interrupted is not None:
                raise self.interrupted()
            if self.boundary:
                if self.first == "guest":
                    self.exchange("pulse")
                self.exchange("challenge")
                self.exchange("finish")
                self.sock.shutdown(socket.SHUT_WR)
                if self.sock.recv(1):
                    raise ValueError("extra_reply")
                result = dict(**self.identity, first_count=self.before["last_count"] + 1,
                              last_count=self.count, chain=self.chain,
                              verdict="PASS", reason="continuous")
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
        self.mark("stream", {"result": result["reason"], "count": self.count})
        if diagnostic is not None:
            self.mark("inspection", diagnostic)
            if diagnostic["boot"] != self.identity["boot"]:
                result.update(verdict="FAIL", reason="guest_restarted")
            elif any(diagnostic[k] != self.identity[k] for k in IDENTITY):
                result.update(verdict="FAIL", reason="identity_changed")
        recovery |= any(e["step"] in ("dispatch", "panic", "kernel_changed")
                        or e["data"].get("case") == "panic" for e in self.steps)
        if recovery and result["verdict"] == "PASS":
            result = dict(verdict="INCOMPLETE", reason="recovery_checks_pending")
        self.mark("close", result)
        save(self.path / "verdict.json", result, "x")
        return result
