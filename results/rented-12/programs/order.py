#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The order of the 25 rounds of results/rented-10, from one round of the public beacon drand that before.md names.

  order.py                 asks the beacon for that round, and prints what order.txt has
  order.py <signature>     the same from a signature that is known, without the network

The seed is the SHA-256 of the signature as a number, modulo 10**9. The list has each of the five ways five times, in the order in which
WAYS names them, and Python's random.Random(seed).shuffle puts it into another order."""
import hashlib
import json
from pathlib import Path
import random
import re
import sys
import urllib.request

WAYS, ROUNDS = ("oops", "irq", "vcpu", "lockup", "write"), 5
URL = "https://api.drand.sh/52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971/public/"  # The chain "quicknet", by its hash


def order(signature):
    seed = int(hashlib.sha256(bytes.fromhex(signature)).hexdigest(), 16) % 10**9
    rounds = [way for way in WAYS for _ in range(ROUNDS)]
    random.Random(seed).shuffle(rounds)
    count = dict.fromkeys(WAYS, 0)
    lines = []
    for number, way in enumerate(rounds, 1):
        count[way] += 1
        lines.append(f"{number:2} {way}-{count[way]}")
    return seed, lines


def main():
    if len(sys.argv) == 2:
        number, signature = "of the signature that was given", sys.argv[1]
    else:
        text = (Path(__file__).resolve().parent.parent / "before.md").read_text(encoding="utf-8")
        number = re.search(r"round (\d+), due at", text)[1]
        with urllib.request.urlopen(URL + number, timeout=20) as answer:
            signature = json.loads(answer.read())["signature"]
    seed, lines = order(signature)
    print(f"# round {number}, signature {signature}, seed {seed}")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
