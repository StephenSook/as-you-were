# SPDX-License-Identifier: Apache-2.0
"""A small language model streams its answer over one TCP connection, and its server's Linux panics in the middle of the
sentence (results/sentence/PLAN.md). This only writes down what was asked and what came; sentence_judge.py gives the verdict.

  sentence.py --run <name> --server <n> --model <file> [--takeover] [--crash] [--tokens <n>]

The model is checked by its SHA-256 and put into the machine before the question. Without --crash nothing is planted: the
same question is asked twice, one after the other, and both answers are kept, which is the trial of the plan. With --crash
the question is asked once, the server panics once the first fifth of the answer has come, and the answer is read on to
its end, or until the caller gives up. After that the same question is asked once more on a new connection.

The machine's network is reached through a public port of virtax that only this computer may use, as in images.py."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import threading
import time

from images import Wire
from stock import let_in
from virtax import Rig, Told, session

IMAGE = ("ghcr.io/ggml-org/llama.cpp:server@sha256:"
         "f5a0ce219f7923ece9c23dbfef6cce3115dbd70339092d8e442cc47066b83343")
MODEL = "48ab3034d0dd401fbc721eb1df3217902fee7dab9078992d66431f09b7750201"
MODEL_BYTES = 386404992
PROMPT = ("Tell a long, calm story about a lighthouse keeper who writes down every ship that passes. "
          "Use many short sentences.")
SEED = 20261228
PORT = 8080
# The program waits for the model, and then starts on it with one thread.
SERVE = ("while [ ! -e /models/ready ]; do sleep 0.2; done; "
         f"exec /app/llama-server -m /models/model.gguf --host 0.0.0.0 --port {PORT} -t 1 -tb 1 -c 4096")
ON_SERVER = "/var/tmp/sentence-model.gguf"
FIRST = 0.2  # the share of the answer that has come when the order to crash is given
BEGINS = 300  # seconds until the program answers its health check for the first time
AFTER_CRASH = 300  # seconds after the order in which the caller waits for the rest of the answer
STOP = re.compile(rb'"stop"\s*:\s*true')
PANIC = b"Kernel panic - not syncing"


def sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def write(path, row):
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, sort_keys=True) + "\n")


def question(tokens):
    body = json.dumps(dict(prompt=PROMPT, n_predict=tokens, stream=True, temperature=0, top_k=1, seed=SEED,
                           cache_prompt=False, ignore_eos=True)).encode()
    return (f"POST /completion HTTP/1.1\r\nHost: model\r\nContent-Type: application/json\r\nContent-Length: {len(body)}\r\n"
            "Connection: close\r\n\r\n").encode() + body


class Answer:
    """One question on one connection, and every piece of bytes that comes on it, with its time."""

    def __init__(self, target, root, name, tokens):
        self.root, self.name, self.tokens = root, name, tokens
        self.wire = Wire(target, timeout=30)
        self.pieces, self.events, self.ended, self.error, self.done = 0, 0, False, None, threading.Event()
        self.bytes = 0
        self.reader = threading.Thread(target=self.read, daemon=True)

    def begin(self):
        write(self.root / "wire.jsonl", dict(answer=self.name, when="before", t_ns=time.monotonic_ns(), found=self.wire.about()))
        self.wire.sock.settimeout(30)
        self.wire.sock.sendall(question(self.tokens))
        write(self.root / "pieces.jsonl", dict(answer=self.name, asked_ns=time.monotonic_ns()))
        self.reader.start()

    def read(self, quiet=AFTER_CRASH):
        tail = carry = b""
        with open(self.root / f"{self.name}.bin", "ab") as raw:
            try:
                self.wire.sock.settimeout(quiet)
                while data := self.wire.sock.recv(65536):
                    now = time.monotonic_ns()
                    raw.write(data)
                    raw.flush()
                    self.pieces += 1
                    self.bytes += len(data)
                    tail = (tail + data)[-4096:]
                    # An event whose mark a piece cut in two is counted once: the last five bytes before stay with it.
                    self.events += (carry + data).count(b"data: ")
                    carry = (carry + data)[-5:]
                    write(self.root / "pieces.jsonl", dict(answer=self.name, t_ns=now, size=len(data)))
                    if STOP.search(tail):
                        self.ended = True
                        break
                else:
                    self.error = "the other end closed it"
            except OSError as e:
                self.error = f"{type(e).__name__}: {e}"
        write(self.root / "pieces.jsonl", dict(answer=self.name, end_ns=time.monotonic_ns(), ended=self.ended,
                                               error=self.error, pieces=self.pieces, bytes=self.bytes))
        self.done.set()

    def finish(self, timeout):
        self.done.wait(timeout)
        found = self.wire.about()
        write(self.root / "wire.jsonl", dict(answer=self.name, when="after", t_ns=time.monotonic_ns(), found=found))
        self.wire.sock.close()
        return self.ended


def look(rig, machine):
    """The start of the machine and of the program in it, as the machine's own Linux says it."""
    try:
        said = rig.again(rig.vx, "machine", "exec", machine, "--no-terminal", "--", "sh", "-c",  # ignored: no pid is told
                         "cat /proc/sys/kernel/random/boot_id; pidof llama-server || true", timeout=30).split()
        return dict(boot=said[0] if said else None, pids=said[1:])
    except (OSError, RuntimeError, subprocess.SubprocessError) as e:
        return dict(error=type(e).__name__)


def healthy(target):
    end = time.monotonic() + BEGINS
    while True:
        try:
            wire = Wire(target, timeout=5)
            try:
                wire.http("GET", "/health", 5)
                return
            finally:
                wire.sock.close()
        except (OSError, RuntimeError, ValueError):
            if time.monotonic() > end:
                raise Told("the model's program did not answer its health check")
            time.sleep(1)


def machine(rig, owner, root, args):
    callers = rig.callers()
    disk = rig.make(owner, "disk", "from-image", IMAGE)["id"]
    rig.vx("disk", "wait", disk, timeout=900)
    net = rig.make(owner, "network", "create")["id"]
    ident = rig.make(owner, "machine", "create", disk, "--name", f"{args.run}-model", "--cpus", "1", "--memory", "1G",
                     "--net", "eth0=" + net, "--wait", "--command", "sh", "--command", "-c", "--command", SERVE)["id"]
    # The model goes to the server, is checked there, and goes from there into the machine.
    with open(args.model, "rb") as f:
        done = subprocess.run(["bash", rig.script, "ssh", rig.number, f"cat > {ON_SERVER}"], stdin=f, capture_output=True,
                              timeout=600)
    if done.returncode:
        raise Told("the model could not be copied to the server")
    there = rig.call("ssh", f"sha256sum {ON_SERVER}", timeout=120).split()[0]
    if there != MODEL:
        raise Told("the model on the server is not the one of the plan")
    put = shlex.join(["timeout", "600", "vx", "machine", "exec", ident, "--input", "--no-terminal", "--", "sh", "-c",
                      "mkdir -p /models && cat > /models/model.gguf.part && mv /models/model.gguf.part /models/model.gguf"
                      " && touch /models/ready"])
    rig.desk(f"set -e; if test -r ./env; then . ./env; fi; {put} < {ON_SERVER}", timeout=660)
    address, port = let_in(rig, owner, ident, PORT, callers)
    target = address, int(port)
    healthy(target)
    write(root / "meta.json", dict(image=IMAGE, model=MODEL, prompt=PROMPT, seed=SEED, threads=1, machine_memory="1G",
                                    tokens=args.tokens, takeover=args.takeover, crash=args.crash, run=args.run, plan=args.plan))
    return ident, target


def watch_console(rig, root, stop):
    """The moment at which the server's console shows its panic line, in the caller's own clock (results/sentence/PLAN-2.md).
    The console is the file that QEMU writes for this server; it is read from where it stands when the watch begins."""
    path = Path(os.environ["AYW_STATE"]) / f"ayw{os.environ['AYW_NET']}-{rig.number}" / "console.txt"
    with open(path, "rb") as f:
        f.seek(0, os.SEEK_END)
        seen = b""
        while not stop.is_set():
            more = f.read()
            if more:
                seen = (seen + more)[-8192:]
                if PANIC in seen:
                    line = seen[seen.index(PANIC):].split(b"\n")[0].decode(errors="replace").strip()
                    write(root / "crash.json", dict(panic_ns=time.monotonic_ns(), line=line))
                    return
            time.sleep(0.005)


def protected(rig, ident):
    status = rig.call("ssh", "/usr/lib/raise/raise status 2>&1; true", timeout=60)
    (rig.root / "status.txt").write_text(status, encoding="utf-8")
    if why := json.loads(rig.again(rig.vx, "machine", "get", ident, "--json")).get("waiting"):
        raise Told("the machine is not protected, so no crash was ordered: " + why)


def played(root, args):
    rig = Rig(args.server, os.getenv("AYW_SERVER"), "qemu")
    rig.root = root
    if os.path.getsize(args.model) != MODEL_BYTES or sha256(args.model) != MODEL:
        raise Told("the model file is not the one of the plan")
    with session(f"sentence-{args.run}") as owner:
        ident, target = machine(rig, owner, root, args)
        write(root / "machine.jsonl", dict(when="before", **look(rig, ident)))
        if not args.crash:
            for name in ("first", "second"):
                answer = Answer(target, root, name, args.tokens)
                answer.begin()
                if not answer.finish(AFTER_CRASH):
                    raise Told(f"the {name} answer of the trial did not end")
            write(root / "machine.jsonl", dict(when="after", **look(rig, ident)))
            return
        if args.takeover:
            protected(rig, ident)
        answer = Answer(target, root, "answer", args.tokens)
        answer.begin()
        end = time.monotonic() + BEGINS
        while answer.events < FIRST * args.tokens and not answer.done.is_set():
            if time.monotonic() > end:
                raise Told("the first fifth of the answer did not come, so no crash was ordered")
            time.sleep(0.05)
        if answer.done.is_set():
            raise Told("the answer ended before the crash, so no crash was ordered")
        order = ["bash", rig.script, "crash", rig.number] + ([] if args.takeover else ["--restart", "10"])
        stop = threading.Event()
        watcher = threading.Thread(target=watch_console, args=(rig, root, stop), daemon=True)
        watcher.start()
        write(root / "crash.json", dict(order_ns=time.monotonic_ns(), events=answer.events, how=order[2:3] + order[4:]))
        crashed = subprocess.run(order, capture_output=True, timeout=600)
        watcher.join(timeout=60)
        stop.set()
        write(root / "crash.json", dict(said_ns=time.monotonic_ns(), code=crashed.returncode))
        answer.finish(AFTER_CRASH)
        write(root / "machine.jsonl", dict(when="after", **look(rig, ident)))
        try:
            healthy(target)
            again = Answer(target, root, "again", args.tokens)
            again.begin()
            again.finish(AFTER_CRASH)
        except (OSError, Told) as e:
            write(root / "pieces.jsonl", dict(answer="again", error=f"{type(e).__name__}: {e}"))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--run", required=True)
    p.add_argument("--server", type=int, required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--takeover", action="store_true", help="the server holds a second Linux of ours")
    p.add_argument("--crash", action="store_true", help="crash the server. Without it the question is asked twice")
    p.add_argument("--tokens", type=int, default=1200)
    p.add_argument("--plan", type=int, default=2, help="the plan by which it is judged: 2 is PLAN-2.md")
    args = p.parse_args()
    if not re.fullmatch("[a-z0-9][a-z0-9-]{0,30}", args.run):
        p.error("run id")
    root = Path("results") / args.run
    root.mkdir(parents=True)
    try:
        played(root, args)
    except Told as e:
        write(root / "interrupted.json", dict(status="INCOMPLETE", why=str(e)))
        print("INCOMPLETE", e, flush=True)
        return 2
    print(f"written down in {root}", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
