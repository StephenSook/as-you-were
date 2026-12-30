#!/usr/bin/env python3
"""What a caller waited for in a row of crashes on a real server: the steps of each comeback, and the repeats of its own TCP.

row_waits.py <folder of the row, such as results/rented-7/row>   a line for each crash, and what they are together

The caller asks one question at a time over one connection from before the first crash. When no answer comes, its Linux sends
the question again by itself, after pauses that double. So the machine can be back and the caller still waits, until the next
repeat. asks.pcap.xz has each of these packets on the caller's clock, and rounds.jsonl how long it heard nothing. The two have
to say the same, or this program ends with an error.

The steps are on another clock: milliseconds from when the crash path told the other processors to stop (second-linux.txt has
steps.txt of each comeback). The caller does not see that stop. It comes up to some tenths of a second after the last answer,
and a row's files do not say when. So a step that is there after a repeat came too late for it, and one before it says nothing.
"""
import json
import lzma
from pathlib import Path
import re
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
import packets  # noqa: E402

# What raise-next writes into steps.txt.
STEPS = dict(told=r"the worker is told of \d+ machines", drives="the server's own drives are there",
             storage="the storage server is started", network="the network is there", goes=r"machine \S+ goes on")
# Of the network's own steps, which run beside each other: all of them together, the loading of modules, and the look for cards.
OWN = dict(own=r'"us":(\d+)\}', modules=r'\["modules",(\d+)\]', cards=r'\["cards named",(\d+)\]')
ROUND = re.compile(r"^---- round (\d+), .*$", re.M)


class Missing(Exception):
    pass


def first(pattern, text, what):
    """The first one is of the comeback. Later the network's program writes a list too, and it has the same words."""
    found = re.search(pattern, text, re.M)
    if not found:
        raise Missing(f"{what} is not there")
    return int(found[1])


def steps(text):
    """Of one comeback, in milliseconds."""
    found = {name: first(rf"steps\.txt: +(\d+) ms {words}$", text, name) for name, words in STEPS.items()}
    return found | {name: round(first(words, text, name) / 1000) for name, words in OWN.items()}


def heard(path):
    """All packets of the connection. The reader of a round's packets wants a file."""
    with tempfile.TemporaryDirectory() as folder:
        plain = Path(folder, "asks.pcap")
        plain.write_bytes(lzma.decompress(path.read_bytes()))
        return packets.read(plain)


def silences(found, count):
    """The longest waits for a packet of the machine, in their order: how long, and when the caller had sent the question
    that waited, both in milliseconds from the machine's last packet before."""
    back = [when for when, sent, *_ in found if not sent]
    longest = sorted(sorted(zip(back, back[1:]), key=lambda pair: pair[0] - pair[1])[:count])
    waits = []
    for before, after in longest:
        asked = [(when, number) for when, sent, _, _, number, _, size in found if sent and size and before < when < after]
        if not asked:
            raise Missing("the caller asked nothing in a silence")
        waits.append(((after - before) / 1e6, [(when - before) / 1e6 for when, number in asked if number == asked[-1][1]]))
    return waits


def look(folder):
    rounds = [json.loads(line) for line in (folder / "rounds.jsonl").read_text(encoding="utf-8").splitlines()]
    _, *parts = ROUND.split((folder / "second-linux.txt").read_text(encoding="utf-8"))
    texts = dict(zip(map(int, parts[::2]), parts[1::2]))
    waits = silences(heard(folder / "asks.pcap.xz"), len(rounds))
    rows = []
    for crash, (silent, asked) in zip(rounds, waits):
        if abs(silent - crash["silent_ms"]) > 1:
            raise Missing(f"crash {crash['crash']}: the packets say {silent:.0f} ms, and rounds.jsonl {crash['silent_ms']}")
        if crash["crash"] not in texts:
            raise Missing(f"crash {crash['crash']}: second-linux.txt has no steps of it")
        rows.append(dict(crash=crash["crash"], silent=round(silent), asked=[round(at) for at in asked], **steps(texts[crash["crash"]])))
    return rows


def main(folder):
    rows = look(folder)
    print("In ms. From the last answer: the caller's sends of the question that waited, and the first answer.")
    print("From the stop of the processors: network there, machine goes on. Then the network's own steps, and of these the modules.")
    for row in rows:
        print(f"crash {row['crash']}: sent at {' '.join(map(str, row['asked']))}, answer at {row['silent']}; "
              f"network {row['network']}, goes on {row['goes']}; own steps {row['own']}, modules {row['modules']}, cards {row['cards']}")
    for name, what in dict(told="the worker is told of the machines", drives="the server's own drives are there",
                           storage="the storage server is started", network="the network is there", goes="the machine goes on",
                           own="the network's own steps together", modules="of them the loading of modules",
                           cards="until the cards have their names", silent="the caller heard nothing for").items():
        print(f"{what}: {min(row[name] for row in rows):,} to {max(row[name] for row in rows):,} ms")
    last = max(len(row["asked"]) for row in rows)
    print(f"answered after {last - 1} sends: {sum(len(row['asked']) < last for row in rows)} of {len(rows)}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        main(Path(sys.argv[1]))
    except (Missing, OSError, ValueError, lzma.LZMAError) as why:
        sys.exit(f"{sys.argv[1]}: {why}")
