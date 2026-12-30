#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The order of the crashes of results/rented-8, from one round of the public beacon drand that before.md names.

  order.py                 asks the beacon for that round, and prints what order.txt has
  order.py <signature>     the same from a signature that is known, without the network
  order.py seeds <row> <control>
                           from two seeds. With those of results/rented-7 it prints the lines of its order.txt

The seed of the row is the SHA-256 of the signature as a number, modulo 10**9. The seed of the control is the same of the SHA-256 of that
SHA-256, written as 64 letters and digits. From a seed come the waits and processors as in results/rented-7: Python's random.Random(seed),
for the first crash randrange(12), and for each later one randint(430, 470) and then randrange(12). The first wait of a part is 60 s."""
import hashlib
import json
from pathlib import Path
import random
import re
import sys
import urllib.request

CHAIN = "52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971"  # The hash of the chain "quicknet": its key, its period and its first round
URL = f"https://api.drand.sh/{CHAIN}/public/"
CRASHES = dict(row=8, control=2)


def seeds(signature):
    first = hashlib.sha256(bytes.fromhex(signature)).hexdigest()
    return [int(one, 16) % 10**9 for one in (first, hashlib.sha256(first.encode()).hexdigest())]


def order(seed, crashes):
    draw = random.Random(seed)
    return [(60 if number == 0 else draw.randint(430, 470), draw.randrange(12)) for number in range(crashes)]


def text(both, crashes):
    lines = ["# <part> <seed>, then each crash of it: how long after the one before it (the first: after the machine answers), and on which processor. "
             "The number is of 12 and is taken from as many as the server has then"]
    for (part, count), seed in zip(crashes.items(), both):
        lines += [f"{part} {seed}", *(f"  {number}  pause {pause} s, processor {processor} of 12" for number, (pause, processor) in enumerate(order(seed, count), 1))]
    return "\n".join(lines) + "\n"


def main(words):
    if words[:1] == ["seeds"] and len(words) == 3:
        return text(map(int, words[1:]), dict(row=6, control=2))
    if words:
        return text(seeds(words[0]), CRASHES)
    number = int(re.search(r"^- The round is \*\*(\d+)\*\*", (Path(__file__).resolve().parent / "before.md").read_text(), re.M)[1])
    with urllib.request.urlopen(urllib.request.Request(f"{URL}{number}", headers={"User-Agent": "order.py"}), timeout=20) as answer:
        its = json.load(answer)
    if its["round"] != number:
        sys.exit(f"the answer is for round {its['round']}")
    return text(seeds(its["signature"]), CRASHES)


if __name__ == "__main__":
    print(main(sys.argv[1:]), end="")
