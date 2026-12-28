#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""The seed of the crashes, from one round of the public beacon drand, so that no person picks the moments.

  seed.py round <number>            asks two servers that hand out the chain quicknet for that round, and prints when it was due, its
                                    signature and the seed
  seed.py signature <signature>     the seed of a signature that is known, without the network
  seed.py moments <seed> <crashes> <least> <most> <processors>
                                    what the seed says of each crash: how many seconds after the one before it, and on which processor

The seed is the SHA-256 of the signature as a number, modulo 10**9. The moments come from Python's random.Random(seed): for each crash
randint(least, most) and then randrange(processors)."""
import hashlib
import json
import random
import sys
import time
import urllib.request

CHAIN = "52db9ba70e0cc0f6eaf7803dd07447a1f5477735fd3f661792ba94600c84e971"  # The hash of the chain quicknet
SERVERS = "https://api.drand.sh", "https://drand.cloudflare.com"
GENESIS, PERIOD = 1692803367, 3  # When round 1 was due, and how many seconds lie between two


def seed(signature):
    return int(hashlib.sha256(bytes.fromhex(signature)).hexdigest(), 16) % 10**9


def ask(server, number):
    with urllib.request.urlopen(urllib.request.Request(f"{server}/{CHAIN}/public/{number}", headers={"User-Agent": "seed.py"}), timeout=20) as answer:
        its = json.load(answer)
    if its["round"] != number:
        sys.exit(f"{server} answered for round {its['round']}")
    return its["signature"]


def moments(seed, crashes, pause, processors):
    draw = random.Random(seed)
    return [(draw.randint(*pause), draw.randrange(processors)) for _ in range(crashes)]


def of_round(number):
    due = time.strftime("%F %T UTC", time.gmtime(GENESIS + (number - 1) * PERIOD))
    if len(said := {ask(server, number) for server in SERVERS}) != 1:
        sys.exit(f"the two servers do not say the same of round {number}")
    signature = said.pop()
    return f"round {number}, due {due}\nsignature {signature}\nseed {seed(signature)}"


def main(words):
    if words[:1] == ["round"] and len(words) == 2:
        return of_round(int(words[1]))
    if words[:1] == ["signature"] and len(words) == 2:
        return f"seed {seed(words[1])}"
    if words[:1] == ["moments"] and len(words) == 6:
        its, crashes, least, most, processors = map(int, words[1:])
        return "\n".join(f"{number:3}  pause {pause} s, processor {processor}" for number, (pause, processor) in enumerate(moments(its, crashes, (least, most), processors), 1))
    sys.exit(__doc__)


if __name__ == "__main__":
    print(main(sys.argv[1:]))
