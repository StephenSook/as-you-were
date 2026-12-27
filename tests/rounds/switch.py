"""A switch that passes nothing in the first moment after a server's card came up, as real ones do. See switch.sh.

switch.py play <device> <milliseconds> <file>
    beside a round, on the computer where the server's card ends as <device>. The file is there from right before the
    crash on. When nothing was heard from the server for a while after that, it lets nothing through any more. From the first frame that the card sends again it counts, and opens then.
    Prints when the server asked for a hardware address and when its first packet to one came, in milliseconds from there.
switch.py judge <what play printed>
"""

import json
import math
import signal
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

# A server that says nothing for so long, while its machines speak all the time, is dead.
QUIET = 0.7
# So long after the switch opened its first packet has to be there. A card that asks once a second can take a whole one.
MOST = 200
AFTER = 5
LONGEST = 600
TABLE = """table netdev raise-switch {{
  chain in {{ type filter hook ingress device {0} priority 0; drop; }}
  chain out {{ type filter hook egress device {0} priority 0; drop; }}
}}"""


def nft(text):
    subprocess.run(["nft", "-f", "-"], input=text.encode(), check=True)


def kind(frame):
    """`asks` for a question about a hardware address, `packet` for one that needed the answer, or nothing."""
    protocol = struct.unpack_from("!H", frame, 12)[0]
    if protocol == 0x0806 and struct.unpack_from("!H", frame, 20)[0] == 1:
        return "asks"
    return "packet" if protocol == 0x0800 and not frame[0] & 1 else None


def play(device, milliseconds, crash):
    signal.signal(signal.SIGTERM, lambda *_: sys.exit("it was stopped"))
    ear = socket.socket(socket.AF_PACKET, socket.SOCK_RAW, socket.htons(3))
    ear.bind((device, 0))
    ear.settimeout(0.01)
    begin, heard, closed, up, opened = time.monotonic(), None, None, None, None
    told = {"passes_nothing_ms": milliseconds, "asked": [], "opened": None, "first": None}
    after = lambda now: round((now - up) * 1000, 1)
    try:
        while not opened or time.monotonic() - opened < AFTER:
            try:
                frame, (*_, way, _, _) = ear.recvfrom(2048)
            except TimeoutError:
                frame, way = b"", socket.PACKET_OUTGOING
            now = time.monotonic()
            if now - begin > LONGEST:
                sys.exit(f"after {LONGEST} s the server was not silent and heard again")
            if way != socket.PACKET_OUTGOING and len(frame) > 21:
                heard = now
                if closed and not up:
                    up = now
                what = kind(frame)
                if up and what == "asks":
                    told["asked"].append(after(now))
                elif opened and what == "packet" and told["first"] is None:
                    told["first"] = after(now)
            if not closed and heard and now - heard > QUIET and crash.exists():
                nft(TABLE.format(device))
                closed = now
                print("closed", flush=True)
            if up and not opened and now - up >= milliseconds / 1000:
                nft("delete table netdev raise-switch")
                opened = time.monotonic()
                told["opened"] = after(opened)
    finally:
        if closed and not opened:
            nft("delete table netdev raise-switch")
    print(json.dumps(told))


def judge(told):
    """Says how long the first packet took once it could pass, and the reasons against a pass and against a verdict."""
    opened, first = told["opened"], told["first"]
    lost = [at for at in told["asked"] if at < opened]
    took = math.inf if first is None else first - opened
    line = (
        f"{len(lost)} questions were lost in the first {opened:.0f} ms after the card came up, "
        f"and the first packet came {took:.0f} ms after that"
    )
    wrong = [f"it had to come within {MOST} ms"] if took > MOST else []
    return line, wrong, [] if lost else ["no question was lost, so nothing had to be asked again"]


def main(words):
    match words:
        case ["play", device, milliseconds, crash]:
            play(device, int(milliseconds), Path(crash))
        case ["judge", path]:
            line, wrong, lacks = judge(json.loads(Path(path).read_text().splitlines()[-1]))
            print(line, *wrong, *lacks, sep="\n")
            verdict = "FAIL" if wrong else "INCOMPLETE" if lacks else "PASS"
            print(verdict)
            sys.exit({"PASS": 0, "FAIL": 1, "INCOMPLETE": 2}[verdict])
        case _:
            sys.exit(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
