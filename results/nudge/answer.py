"""Does `raise-net nudge` shorten the wait of a far end after a crash? PLAN-2.txt says the rule, this program goes by it.

  answer.py stuck <round>...    each round: which far ends were stuck, by what was there before the program could act
  answer.py more <round>...     ends with 0 when three rounds of each kind have a stuck far end, with 1 when more are needed
  answer.py say <round>...      the table, and the answer

`stuck_before` gets only the packets up to the moment at which the second Linux told virtax's worker of its machines. At that
moment there is no network yet, and nothing of raise-net has begun. So it cannot know how the round ended."""
import statistics
import sys
from pathlib import Path

import judge

# After that moment the machines of this test server went on within 0.50 to 1.11 s in the 14 rounds of today that were not slow. A
# repeat that comes while the network comes may still reach the machine by itself, also a little before the network is there.
FROM, TO = 0.45, 1.2
NEEDED, APART = 3, 0.2


def stuck_before(port, packets, moment):
    """Whether the far end has something unanswered at that moment, and none of its next repeats is due while the network comes.
    TCP doubles its wait each time. Also gives when the repeats are due, in s from that moment."""
    if any(one["at"] > moment for one in packets):
        raise ValueError("a packet from after the moment was handed over")
    mine = [one for one in packets if one.get("port") == port]
    confirmed = None
    for one in mine:
        if one["comes"] and (confirmed is None or judge.newer(one["ack"], confirmed)):
            confirmed = one["ack"]
    tries = [one["at"] for one in mine if not one["comes"] and one["size"] and one["seq"] == confirmed]
    if len(tries) < 2:
        return False, []
    wait = 2 * (tries[-1] - tries[-2])
    due = [tries[-1] + wait]
    while due[-1] <= moment + TO:
        wait *= 2
        due.append(due[-1] + wait)
    due = [one - moment for one in due]
    return not any(FROM <= one <= TO for one in due), due


def look(folder):
    told, packets, facts = judge.read(folder)
    begun, there, goes = judge.when(folder)
    if begun is None:
        raise ValueError(f"{folder}: steps.txt does not say when the worker was told")
    moment = told["dead"] + begun / 1000
    before = [one for one in packets if one["at"] <= moment]
    ends = []
    for end in told["ends"]:
        # A machine that says nothing by itself gives the program no number, so those far ends cannot be helped. That is known before.
        if end["kind"] == "both":
            stuck, due = stuck_before(end["port"], before, moment)
            ends.append({"port": end["port"], "rto": end.get("rto"), "stuck": stuck, "due": due, "late": judge.waited(end, told)})
    return {"name": folder.name, "on": facts["switch"] != "off", "away": told["back"] - told["dead"], "told": begun, "goes": goes,
            "ends": ends, "wrong": judge.judge(folder)[5]}


def number(one):
    """How long after the machine answered again its stuck far ends waited for an answer: the middle one of them."""
    late = [end["late"] for end in one["ends"] if end["stuck"]]
    if not late:
        return None
    return float("inf") if None in late else statistics.median(late)


def enough(rounds):
    return all(sum(one["on"] == kind and number(one) is not None for one in rounds) >= NEEDED for kind in (False, True))


def answer(rounds):
    off, on = (sorted(number(one) for one in rounds if one["on"] == kind and number(one) is not None) for kind in (False, True))
    harm = [one["name"] for one in rounds if one["wrong"]]
    if harm:
        return f"NOT SHOWN: something was wrong in {', '.join(harm)}, and that is told first"
    if not enough(rounds):
        return f"NOT SHOWN: {len(off)} rounds without it and {len(on)} with it have a stuck far end, and {NEEDED} of each are needed"
    both = f"without it {off[0]:.3f} to {off[-1]:.3f} s in {len(off)} rounds, with it {on[0]:.3f} to {on[-1]:.3f} s in {len(on)}"
    return f"SHOWN: {both}" if off[0] - on[-1] >= APART else f"NOT SHOWN: {both}: they are not {APART} s apart"


def main(words):
    rounds = [look(Path(name)) for name in words[1:]]
    if words[0] == "more":
        return 0 if enough(rounds) else 1
    for one in rounds:
        ends = ", ".join(f"{end['rto'] or '?'} ms {'STUCK' if end['stuck'] else 'not'}"
                         + (f" {end['late']:.3f}" if words[0] == "say" and end["late"] is not None else "") for end in one["ends"])
        what = ""
        if words[0] == "say":
            what = "; none stuck" if number(one) is None else f"; middle of the stuck {number(one):.3f} s"
        print(f"{one['name']:8} {'on ' if one['on'] else 'off'} away {one['away']:.3f} s, told {one['told']}, goes on {one['goes']} ms; "
              f"{ends}{what}{'  FAIL' if one['wrong'] else ''}")
    if words[0] == "say":
        print(answer(rounds))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
