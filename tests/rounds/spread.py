"""The list of a series in which the three servers of a cluster crash one after the other.

  spread.py <seed>      its thirty runs, as three.sh takes them, each with the times of its three crashes in seconds
                        after the first one, and the worker on which a new machine is made after the last one

The seed gives all of it. Each of the six orders of the servers comes five times. The time from one crash to the next is
short (up to 3 s, so a server can crash while another one is away), middle (up to 12 s) or long (up to 30 s). Each of the
nine pairs of such times comes three times, and short, short comes three times more. So all is over within a minute."""
from itertools import permutations, product
import random
import sys

PAUSES = ((.1, 3), (3.1, 12), (12.1, 30))
ROUNDS = 30


def plan(seed):
    rng = random.Random(seed)
    orders = list(permutations((1, 2, 3))) * 5
    pauses = list(product(PAUSES, repeat=2)) * 3 + [(PAUSES[0], PAUSES[0])] * 3
    workers = ["worker-2", "worker-3"] * (ROUNDS // 2)
    for drawn in (orders, pauses, workers):
        rng.shuffle(drawn)
    for order, two, worker in zip(orders, pauses, workers, strict=True):
        first, second = (rng.randint(round(low * 10), round(high * 10)) for low, high in two)
        yield dict(zip(order, (0, first / 10, (first + second) / 10), strict=True)), worker


def lines(seed, name="run", kind="ours NEW release", options="--moved --point"):
    for number, (times, worker) in enumerate(plan(seed), 1):
        yield (f"  {name}-{number} {kind} {options} --spread " + ",".join(f"{n}@{at:g}" for n, at in times.items())
               + f" --new {worker}")


if __name__ == "__main__":
    if len(sys.argv) != 2 or not sys.argv[1].isdecimal():
        sys.exit(__doc__)
    print("\n".join(lines(int(sys.argv[1]))))
