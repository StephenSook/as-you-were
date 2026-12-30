#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""No person picks the moment of a crash: a public beacon does. drand's quicknet gives out a new number every 3 s, signed by
several parties together, and its answer to a question for a number that is not due yet is an error.

  beacon.py serve <folder>
        Answers what a row asks for in that folder (chain.py run --beacon <folder>). The row runs in a net with no way to the
        internet, so this runs beside it, outside of that net. It ends when somebody ends it.
  beacon.py check <folder> [--ask]
        Every draw once more from its number and its signature: that the row named the number before its time, and that the
        pause and the processor follow from it. With --ask the beacon is asked for each number again.

A row names the first round that is due LEAD seconds later or more, and writes that down before anything else. The value of a
round is the SHA-256 of its signature, as drand has it. The pause is that value modulo 30, in seconds, and counts from GRACE
seconds after the round is due. The processor is the value divided by 30, modulo 4. When the beacon does not answer there is no
crash until it does, and `late_s` of that crash says how long that took. After WAIT seconds without an answer the row ends."""
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import urllib.error
import urllib.request

URL = "https://api.drand.sh/v2/beacons/quicknet/rounds/"
GENESIS, PERIOD = 1692803367, 3  # of quicknet: when round 1 was due, and how often one comes
LEAD, GRACE = 10, 2  # s from the naming of a round until it is due at the earliest, and from then until a pause begins
PAUSES, PROCESSORS = 30, 4
WAIT = 600
TOO_EARLY = 425


def due(number):
    """When a round is due, in seconds since 1970."""
    return GENESIS + (number - 1) * PERIOD


def named(now):
    """The first round that is due LEAD seconds from now or later."""
    return int(-(-(now + LEAD - GENESIS) // PERIOD)) + 1


def drawn(signature):
    """The pause in seconds and the processor that a signature stands for."""
    value = int(hashlib.sha256(bytes.fromhex(signature)).hexdigest(), 16)
    return value % PAUSES, value // PAUSES % PROCESSORS


def ask(number):
    """What the beacon says of a round: the status, and its signature when it is there."""
    try:
        with urllib.request.urlopen(URL + str(number), timeout=5) as answer:
            its = json.loads(answer.read())
            return answer.status, its["signature"] if its["round"] == number else None
    except urllib.error.HTTPError as error:
        return error.code, None
    except (OSError, ValueError, KeyError) as error:
        return type(error).__name__, None


def write(path, what):
    """In one step, so that nobody reads half of it."""
    new = path.with_name(path.name + ".new")
    new.write_text(json.dumps(what) + "\n")
    os.replace(new, path)


def answer(folder, asked, ask=ask, clock=time.time, sleep=time.sleep):
    """Answers one question of a row: once before the round is due, to show that it is not there yet, and then until it is."""
    number = json.loads(asked.read_text())["round"]
    before, tries = ask(number)[0], []
    while True:
        sleep(max(due(number) - clock(), 0.5 if tries else 0))
        status, signature = ask(number)
        if signature:
            break
        tries.append(status)
    write(folder / f"{asked.stem}.came", dict(round=number, signature=signature, before=before, missed=len(tries), came=round(clock(), 3)))


def serve(folder):
    folder.mkdir(exist_ok=True)
    while True:
        for asked in sorted(folder.glob("*.asks")):
            if not asked.with_suffix(".came").exists():
                answer(folder, asked)
        time.sleep(0.1)


def draw(folder, crash, still=lambda: None, clock=time.time, sleep=time.sleep):
    """For the row: names a round and waits for it. Gives when to crash, in seconds since 1970, and all that the draw was."""
    at = clock()
    number = named(at)
    write(folder / f"{crash}.asks", dict(crash=crash, round=number, named=round(at, 3), due=due(number)))
    came = folder / f"{crash}.came"
    while not came.exists():
        if clock() > due(number) + WAIT:
            raise TimeoutError(f"no answer of the beacon for {WAIT} s after round {number} was due")
        still()
        sleep(0.05)
    its = json.loads(came.read_text())
    if its["round"] != number:
        raise ValueError(f"the answer is for round {its['round']}, and {number} was named")
    pause, processor = drawn(its["signature"])
    return due(number) + GRACE + pause, dict(crash=crash, named=round(at, 3), due=due(number), pause=pause, processor=processor, **its)


def wrong(one):
    """What does not follow from the number of a draw and its signature."""
    said = []
    if one["due"] != due(one["round"]) or one["round"] != named(one["named"]):
        said.append(f"the round is not the first one that is due {LEAD} s after it was named")
    if one["before"] != TOO_EARLY:
        said.append(f"the beacon did not say before that the round is not there yet, but {one['before']}")
    if one["came"] < one["due"]:
        said.append("the answer is older than the round")
    if (one["pause"], one["processor"]) != drawn(one["signature"]):
        said.append("the pause or the processor is another one")
    return said


def check(path, ask=None):
    draws, faults = [json.loads(line) for line in path.read_text().splitlines()], 0
    for number, one in enumerate(draws, 1):
        said = wrong(one)
        if one["crash"] != number:
            said.append(f"this is crash {one['crash']}, and {number} is due")
        if ask and ask(one["round"])[1] != one["signature"]:
            said.append("the beacon has another signature for it, or does not answer")
        faults += bool(said)
        print(f"{one['crash']:4}  round {one['round']}, named {one['due'] - one['named']:.1f} s before it was due, pause {one['pause']} s, processor {one['processor']}"
              + (f". WRONG: {'; '.join(said)}" if said else ""))
    print(f"{len(draws)} draws, {faults} wrong" + (", each signature asked for again" if ask else ""))
    return 0 if draws and not faults else 1


def main():
    words = sys.argv[1:]
    if len(words) == 2 and words[0] == "serve":
        return serve(Path(words[1]))
    if words[:1] == ["check"] and len(words) in (2, 3) and words[2:] in ([], ["--ask"]):
        return check(Path(words[1]) / "draws.jsonl", ask if words[2:] else None)
    sys.exit(__doc__)


if __name__ == "__main__":
    sys.exit(main())
