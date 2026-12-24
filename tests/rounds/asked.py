"""A caller asks one thing, hears the answer, and then neither side says anything for a while. Is the way still open?

  asked.py machine <any address>
      the machine's own program. It says nothing that it was not asked for. Port 8081 (UDP) has to be public.
  asked.py caller <public address> <any port> <public UDP port>
      outside. Reads `crash` right before the crash and `again` when it is to ask once more at the end, and prints how long
      it waited for each answer.
  asked.py judge asked <what the caller printed> <any file>
      devices.txt and steps.txt have to be beside what the caller printed.

A caller who never stops asking hides a way that closed behind the first answer: whatever the machine sends opens it again.
So the rounds of ways.py do not notice, and neither did this one while run.py played beside it: a raise-net with that fault
passed three times out of three. Alone with this caller it failed each time. Nothing else may talk to a machine here, and
the round says nothing of the machine itself but that it is the one from before: it answers with a word that it made up once.
"""

import json
import os
import re
import socket
import sys
import threading
import time
from pathlib import Path

PORT = 8081
# An answer that takes longer than this had a crash in between. Without one it takes a few milliseconds.
PROMPT = 0.5
# How long nothing is said after the first answer. The server's own system has to look at its devices in this time.
QUIET = 5
# How often one question is sent until it is answered. The first one after the crash has to come through at once: TCP would
# send it so late that udev may have looked at the devices by then.
EVERY = 0.02


def machine():
    door = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    door.bind(("0.0.0.0", PORT))
    life = os.urandom(8).hex().encode()
    while True:
        question, caller = door.recvfrom(100)
        door.sendto(question + b" " + life, caller)


class Caller:
    def __init__(self, address, port):
        self.way = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.way.connect((address, port))
        self.way.settimeout(EVERY)
        self.asked, self.life = 0, None
        self.ask()

    def ask(self):
        """How long the answer took."""
        self.asked += 1
        begin = time.monotonic()
        while time.monotonic() - begin < 120:
            sent = time.monotonic()
            try:
                self.way.send(b"%d" % self.asked)
                question, life = 0, None
                while question != self.asked:
                    question, life = self.way.recv(100).split()
                    question = int(question)
            except OSError:  # none yet, or the server says that nothing is there
                time.sleep(max(0, sent + EVERY - time.monotonic()))
                continue
            if life != (self.life or life):
                sys.exit("another machine answers, or it was started anew")
            self.life = life
            return time.monotonic() - begin
        sys.exit(f"question {self.asked} was not answered for two minutes")


def caller(address, port):
    side = Caller(address, port)
    print("ready", flush=True)
    orders = {"crash": threading.Event(), "again": threading.Event()}

    def listen():
        for order in sys.stdin:
            if order.strip() in orders:
                orders[order.strip()].set()

    threading.Thread(target=listen, daemon=True).start()
    begin, longest = time.monotonic(), 0
    while longest < PROMPT or not orders["crash"].is_set():
        longest = side.ask()
        time.sleep(0.002)
        if time.monotonic() - begin > 300:
            sys.exit("the server was never silent")
    time.sleep(QUIET)
    quiet = side.ask()
    if not orders["again"].wait(300):
        sys.exit("nothing said that it is to ask again")
    print(json.dumps({"silence_s": longest, "after_quiet_s": quiet, "again_s": side.ask()}), flush=True)


def judge(told, steps, devices):
    """What each answer took, the reasons against a pass and those against a verdict."""
    lines = [
        f"the answer that was asked for when the server died came after {told['silence_s']:.3f} s",
        f"the next one, asked for {QUIET} s later, came after {told['after_quiet_s']:.3f} s",
        f"the one after udev had looked at the devices anew came after {told['again_s']:.3f} s",
    ]
    wrong = [
        f"the way was closed {when}"
        for when, took in (("after the first answer", told["after_quiet_s"]), ("at the end", told["again_s"]))
        if took > PROMPT
    ]
    back = re.search(r"^ *(\d+) ms machine \S+ goes on$", steps, re.MULTILINE)
    # Microseconds since the start of the second Linux, as udev notes it.
    looked = re.search(r"^vx-ing .*USEC_INITIALIZED=(\d+) .*/99-default\.link", devices, re.MULTILINE)
    lacks = []
    if not back or not looked:
        lacks.append(
            "it is not known when the machine went on, or when udev looked at vx-ing with its own 99-default.link"
        )
    elif int(looked[1]) / 1000 > int(back[1]) + QUIET * 1000:
        lacks.append("udev looked at vx-ing only after the question")
    else:
        lines.append(f"udev looked at vx-ing {int(looked[1]) / 1000 - int(back[1]):.0f} ms after the machine went on")
    return lines, wrong, lacks


def main(words):
    match words:
        case ["machine", _]:
            machine()
        case ["caller", address, _, udp]:
            caller(address, int(udp))
        case ["judge", "asked", path, _]:
            path = Path(path)
            told = json.loads(path.read_text().splitlines()[-1])
            beside = (path.with_name(name).read_text() for name in ("steps.txt", "devices.txt"))
            lines, wrong, lacks = judge(told, *beside)
            print(*lines, *(f"  {reason}" for reason in wrong + lacks), sep="\n")
            verdict = "FAIL" if wrong else "INCOMPLETE" if lacks else "PASS"
            print(f"{verdict} ({len(wrong)} wrong, {len(lacks)} not measured)")
            sys.exit({"PASS": 0, "FAIL": 1, "INCOMPLETE": 2}[verdict])
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
