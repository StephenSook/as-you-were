#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""What the server that asks writes down anyway, shown line by line for a recording of the terminal. It only reads, sends nothing and
writes into no file.

  show.py caller <folder of the round> <file of the console>    each answer: this server's clock, the answer's number, the first eight
                                                                signs of the machine's boot id and of its program's start, and the
                                                                age of the machine in seconds
  show.py console <folder of the round> <file of the console>   the lines of the crashing server's console with "Kernel panic" or "raise-"

Both begin when the connection is opened. They end 20 s after the second panic, when the round has its word, or after 25 minutes."""
from datetime import datetime, timezone
from pathlib import Path
import re
import sys
import time

view, folder, console = sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3])
begin, limit = console.stat().st_size, time.monotonic() + 1500
WANTED = re.compile(r"Kernel panic|raise-")
seconds = lambda: time.monotonic()


class Lines:
    """The whole lines that come into a file from a place on."""
    def __init__(self, path, place):
        self.file, self.rest = path.open("rb"), b""
        self.file.seek(place)

    def new(self):
        *whole, self.rest = (self.rest + self.file.read()).split(b"\n")
        return [line.decode(errors="replace").replace("\0", "").rstrip("\r") for line in whole]


while not (folder / "asks.txt").exists() and seconds() < limit:
    time.sleep(0.05)
said, asks, panics, over = Lines(console, begin), Lines(folder / "asks.txt", 0), 0, None
while seconds() < limit and not (over and seconds() > over) and not (folder / "word.txt").exists():
    for line in filter(WANTED.search, said.new()):
        if "Kernel panic" in line and "end Kernel panic" not in line:
            panics += 1
            over = over or (seconds() + 20 if panics == 2 else None)
        if view == "console":
            print(line, flush=True)
    for line in asks.new():
        words = line.split()
        if view == "caller" and len(words) > 7:
            clock = datetime.now(timezone.utc).strftime("%H:%M:%S.%f")[:-4]
            print(f"{clock}   answer {int(words[2]):6,}   machine {words[5][:8]}   program {words[6][:8]}   up {float(words[7]):8.2f} s", flush=True)
    time.sleep(0.01)
