#!/usr/bin/env python3
"""What is in the silence that a caller meets when its server's Linux crashes and the machine goes on.

two_seconds.py <folder of a series on a real server, such as results/rented-2>   a table, a column for each round, and FACT lines

Two clocks tell it. The caller's says when the last answer before the crash came and when the first one after it. The
server's processor has a time counter that runs on from one Linux into the next. The crash path wrote down where it stood when
it told the other processors to stop, and each step of the comeback was written down with the time since then: in wakes.jsonl
(`after_ms`, by the first program of the second Linux) and in steps.txt. Both files are in kept.txt of a round.

The caller does not see that stop. It lies between the last sign of life that came from the server (an answer, a packet or
the answer to a ping) and the first ping that was never answered. The processor that crashes says its last words before it
stops the others. If the server takes in its packets on that one, a ping is lost while the machine still sends. Then the
latest moment for the stop comes from the first ping that was heard again: the server hears nothing before its cards are up.
So the first and the last part of a silence are given as "at least" and "at most", and all others to the millisecond. Together they are the silence, always. That proves nothing about the two clocks, so
these are compared by something else: the server hears pings again when the step of its network ends. Where the two do not say the
same, this program ends with an error, as it does when a step is missing.

It is no judge. The silence is the one that the judges found (rounds.jsonl). It needs Linux, as packets.py does.
"""
import json
import math
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True
import packets  # noqa: E402

NEAR = 5  # ms: the times of packets.pcap are nearer than that to the caller's, and so must those of the pings be
# What raise-next writes into steps.txt, by the end of which part it is.
STEPS = dict(told=r"the worker is told of \d+ machines", drives="the server's own drives are there",
             storage="the storage server is started", network="the network is there", goes="machine {machine} goes on")
ROWS = dict(
    stop="from the last answer until the crash path tells the other processors to stop",
    linux="until the first program of the second Linux runs",
    told="until virtax's worker is told of the machines",
    drives="until the server's own drives are there",
    storage="until the storage server is started",
    network="until the network is there",
    goes="until the machine goes on",
    answer="until its first answer is at the caller")


class Missing(Exception):
    pass


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def one(pattern, text, what):
    found = re.findall(pattern, text, re.M)
    if len(found) != 1:
        raise Missing(f"{what}: {len(found)} times, not once")
    return found[0]


def widest(times):
    """Where the longest wait between two of them ends."""
    return max(range(1, len(times)), key=lambda at: times[at] - times[at - 1])


def pings(folder, began):
    """Each answered ping: when it was sent and answered, in ms of the caller's clock, and its number."""
    found = []
    for line in (folder / "second-ruler.txt").read_text().splitlines():
        if not line.startswith("#"):
            when, number, took = line.split()
            at = (float(when) - began) * 1000
            found.append((at - float(took), at, int(number)))
    return found


def look(folder):
    judged, = (folder / "judged").glob("*-panic")
    meta = json.loads((judged / "meta.json").read_text())
    verdict, = (row for row in rows(judged.parent / "rounds.jsonl") if row["case"] == "panic")
    answers = [row["t_ms"] for row in rows(judged / "guest.jsonl")]
    at = widest(answers)
    last, silence = answers[at - 1], answers[at] - answers[at - 1]
    if silence != verdict["silence_ms"]:
        raise Missing(f"the longest wait is {silence} ms, and the judges say {verdict['silence_ms']}")

    # The steps of the server, in ms since the crash path told the other processors to stop.
    kept = (folder / "kept.txt").read_text(encoding="utf-8")
    steps = one(r"^== /run/raise/steps\.txt\n((?: *\d+ ms .*\n)+)", kept, "steps.txt")
    since = dict(linux=int(one(rf'^\{{"boot":"{meta["server_boot_before"]}".*?"after_ms":(\d+)', kept, "after_ms")))
    for name, words in STEPS.items():
        words = words.format(machine=re.escape(meta["after"]["id"]))
        since[name] = int(one(rf"^ *(\d+) ms {words}$", steps, words))
    if list(since.values()) != sorted(since.values()):
        raise Missing(f"the steps are not in their order: {since}")
    network = json.loads(one(r'^(\{"keys":.*\})$', kept, "net.txt"))
    took = {name: us / 1000 for name, us in network["steps_us"]}

    # The caller's side, in ms of its clock. The pings have the time of day, and the order to crash has both.
    order, = (row["data"] for row in rows(judged / "events.jsonl") if row["step"] == "panic")
    began = order["asked_ns"] / 1e9 + float((folder / "old-connection/server-b-raw-to-wall.txt").read_text()) - order["asked_ms"] / 1e3
    came = [packet[0] / 1e6 for packet in packets.read(judged / "packets.pcap") if not packet[1]]
    pinged = pings(folder, began)
    back, heard = widest(came), widest([ping[1] for ping in pinged])
    before, after = pinged[heard - 1], pinged[heard]
    if abs(after[1] - came[back]) > NEAR:
        raise Missing(f"the first packet came at {came[back]:.0f} ms and the first answer to a ping at {after[1]:.0f}")
    each = (after[0] - before[0]) / (after[2] - before[2])  # ms from one ping to the next
    up = took["cards up"] + took["silence ended"]  # the last two steps of its network
    least = max(0, math.floor(max(came[back - 1], before[1]) - last))
    most = math.ceil(before[0] + each - last)
    if least > most:
        most = math.ceil(after[0] - last - since["network"] + up)
    if not least <= most <= silence - since["goes"]:
        raise Missing(f"the stop lies {least} to {most} ms after the last answer, and {silence - since['goes']} ms are left for it")

    # The server hears nothing before its cards are up, and hears again soon after.
    first, lost = after[0] - last, after[0] - each - last
    if lost > most + since["network"] or first < least + since["network"] - up:
        raise Missing(f"the clocks do not fit: the network is there {least + since['network']} to {most + since['network']} ms after "
                      f"the last answer, and the first ping that the server heard was sent {first:.0f} ms after it")

    parts, ended = dict(stop=(least, most)), 0
    for name, ms in since.items():
        parts[name], ended = (ms - ended, ms - ended), ms
    parts["answer"] = silence - ended - most, silence - ended - least
    return dict(name=folder.name, build=meta["provenance"]["build"], silence=silence, parts=parts, back=ended - since["linux"],
                rest=silence - ended, whole=network["us"] / 1000, modules=took["modules"], opened=took["worker: opened"],
                there=(least + since["network"], most + since["network"]), heard=first, lost=lost, waited=after[1] - after[0])


def shown(least, most):
    return f"{least:,}" if least == most else f"{least:,} to {most:,}"


def main(series):
    found = [look(folder) for folder in sorted(series.glob("*/")) if any(folder.glob("judged/*-panic")) and (folder / "kept.txt").is_file()]
    if not found:
        raise Missing(f"{series}: no round with a crash and the steps of its comeback")
    build, = {one["build"] for one in found}

    def line(what, cells):
        print(f"{what:<82}" + "".join(f"{cell:>16}" for cell in cells))

    line("ms", [one["name"] for one in found])
    for name, what in ROWS.items():
        line(what, [shown(*one["parts"][name]) for one in found])
    line("together, the silence that the judges found", [f"{one['silence']:,}" for one in found])
    print("\nBeside each other, from the word to the worker on: the network, the drives and the storage server. Of the network, ms:")
    line("all its steps", [f"{one['whole']:.0f}" for one in found])
    line("  the kernel modules that it needs", [f"{one['modules']:.0f}" for one in found])
    line("  virtax's own network opened, for its worker", [f"{one['opened']:.0f}" for one in found])
    print("\nDo the two clocks fit? ms after the last answer:")
    line("the network is there, by the server's clock", [shown(*one["there"]) for one in found])
    line("the last ping that was lost was sent, by the caller's", [f"{one['lost']:,.0f}" for one in found])
    line("the first ping that the server heard was sent, by the caller's", [f"{one['heard']:,.0f}" for one in found])
    line("and its answer took, ms", [f"{one['waited']:.0f}" for one in found])
    print()

    def fact(name, unit, value, n=1, worst=None):
        print("FACT " + json.dumps(dict(id=f"{series.name}-{name}", value=value, unit=unit, n=n, worst=worst, commit=build,
                                        run=f"python3 tests/rounds/two_seconds.py results/{series.name}")))

    for one in found:
        for name, what in ROWS.items():
            least, most = one["parts"][name]
            exact = least == most
            fact(f"{one['name']}-within-{name}", f"ms {what}" + ("" if exact else ", at least, worst: at most"), least, 1, None if exact else most)
        for name, what in dict(whole="that the network's steps took together", modules="of them for the kernel modules that it needs",
                               waited="until the first ping that the server heard was answered").items():
            fact(f"{one['name']}-within-{name}", f"ms {what}", round(one[name]))
    for name, what, values in (
            ("linux", ROWS["linux"], [one["parts"]["linux"][0] for one in found]),
            ("back", "from then until the machine goes on", [one["back"] for one in found]),
            ("rest", "of the silence before the stop and after the machine goes on", [one["rest"] for one in found]),
            ("whole", "that the network's steps took together", [round(one["whole"]) for one in found]),
            ("modules", "of them for the kernel modules that it needs", [round(one["modules"]) for one in found])):
        fact(f"within-{name}", f"ms {what}, the shortest of the rounds, worst: the longest", min(values), len(values), max(values))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        main(Path(sys.argv[1]).resolve())
    except (Missing, OSError, ValueError, KeyError) as error:
        sys.exit(f"two_seconds.py: {type(error).__name__}: {error}")
