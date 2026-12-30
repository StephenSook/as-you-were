#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""On which processor the first crash of each of the 50 rounds comes, from one round of the public beacon drand.

  order.py <round of the beacon>              asks the beacon for that round, and prints what order.txt has
  order.py <round of the beacon> <signature>  the same from a signature that is known, without the network

The round is named in starts.txt before it is due, and after server.txt and server.json are public. The seed is the SHA-256 of the
signature as a number, modulo 10**9. Python's random.Random(seed) then draws 50 times one of all processors but processor 0, each time out
of all of them. The second crash of each round is on processor 0: Linux gives that number to the processor on which it starts, so it is the
one that had crashed before."""
import hashlib
import json
from pathlib import Path
import random
import sys
import urllib.request

HERE = Path(__file__).resolve().parent
ROUNDS = 50
URL = "https://api.drand.sh/52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971/public/"  # The chain "quicknet", by its hash


def order(signature, processors):
    seed = int(hashlib.sha256(bytes.fromhex(signature)).hexdigest(), 16) % 10**9
    draw = random.Random(seed)
    return seed, [1 + draw.randrange(processors - 1) for _ in range(ROUNDS)]


def main():
    number, processors = int(sys.argv[1]), json.loads((HERE / "server.json").read_text(encoding="utf-8"))["processors"]
    if not isinstance(processors, int) or processors < 2:
        sys.exit("server.json does not say how many processors the server has")
    if len(sys.argv) > 2:
        signature = sys.argv[2]
    else:
        with urllib.request.urlopen(URL + str(number), timeout=20) as answer:
            said = json.loads(answer.read())
        if said["round"] != number:
            sys.exit(f"the beacon answered with round {said['round']}")
        signature = said["signature"]
    seed, drawn = order(signature, processors)
    print(f"# round {number}, signature {signature}, seed {seed}, {processors} processors")
    print("\n".join(f"{n:2} {first} 0" for n, first in enumerate(drawn, 1)))


if __name__ == "__main__":
    main()
