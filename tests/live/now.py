#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""now.json, the one file that the live page reads beside its plan, out of the rounds that were judged.

  now.py build                          writes $LIVE/now.json
  now.py check <file> [<public one>]    ends with 2 when this may not go out, or when it takes back what the public one says

$LIVE is a folder on the server that asks. slot.py keeps in it:
  rounds/round-<n>.begun         this slot has been begun. It is never begun a second time
  rounds/round-<n>/entry.json    what news.py made of the round, when it is judged
  rounds/round-<n>.told.json     what was told of a round that has no entry which can be read. It stays, whatever comes later
  safety.txt                     the safety check that failed. Nothing takes it away again
  signer                         my own computer signs the logins on the console of the server that crashes. Its program touches this file
                                 every 30 s from there, as long as it can sign. When the file is older than SIGNS seconds nothing is crashed

A stop holds for good. It comes after two lost rounds in a row, after three in all, or after a safety check that failed. Only a held round ends
a row of losses: one that is NOT HELD or did not begin is no loss, and no proof of the opposite either.
Every doubt stops too: a round that was begun and has no entry when it has to be over, or one that cannot be read, is a safety check that failed.
$PRIVATE_HASHES names the file with the hashes of the private words (private.py). Without it nothing is built and nothing is checked. One of these
words in what should go out is a safety check that failed, too."""
import json
import os
from pathlib import Path
import sys
import tempfile
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import news  # noqa: E402
import plan  # noqa: E402
import private  # noqa: E402

KEYS = ("schema", "at_utc", "state", "stopped", "lost", "playing", "judging", "rounds")
STATES = ("live", "paused", "ended")
SIGNS, AHEAD = 120, 60  # s. The clocks of the two computers may differ by so much.
OVER = 3000  # s after a slot. A round that has no entry by then gets none any more: with all that slot.py allows its program has ended before that.
ROW, ALL = "two rounds in a row were lost", "three rounds were lost"
SAFETY = dict(programs="a program is not the one that the plan names", protected="the server does not say that it is protected",
              hardware="the server's hardware reported a fault", port="a port of a machine was open to others, or may have been",
              broke="one of my programs broke off in a round", private="a word that may not go out was in the news")
FAILED = "a safety check failed"
WHYS = (ROW, ALL, FAILED, *(f"{FAILED}: {text}" for text in SAFETY.values()))


def unsafe(live, name):
    """Writes down that this safety check failed. The first one stays."""
    try:
        with (live / "safety.txt").open("x", encoding="utf-8") as file:
            file.write(name + "\n")
    except FileExistsError:
        pass


def stopped(rounds, live):
    """Why no crash comes any more, in one of the sentences of WHYS, or None."""
    if os.path.lexists(live / "safety.txt"):  # Also a link that leads nowhere, and also when it cannot be read.
        try:
            name = (live / "safety.txt").read_text(encoding="utf-8").strip()
        except (OSError, ValueError):
            name = None
        return f"{FAILED}: {SAFETY[name]}" if name in SAFETY else FAILED
    lost = row = 0
    for one in rounds:
        lost += one["result"] == "LOST"
        row = row + 1 if one["result"] == "LOST" else 0 if one["result"] == "HELD" else row
        if row == 2 or lost == 3:
            return ROW if row == 2 else ALL
    return None


def signs(live, at):
    """Whether my computer signed on until just now."""
    try:
        return -AHEAD <= at - (live / "signer").stat().st_mtime <= SIGNS
    except OSError:
        return False


def judged(folder, number, slot):
    """The entry of a round. When it cannot be taken as it is, the word alone stands there, and never HELD: so no round is hidden. It is LOST when the
    files show that. What was told once is kept, because files that are still written could say something else the next time."""
    told = folder.with_name(folder.name + ".told.json")
    try:
        if told.exists():
            one = json.loads(told.read_text(encoding="utf-8"))
            news.check(one)
            return one
        one = json.loads((folder / "entry.json").read_text(encoding="utf-8"))
        news.check(one)
        if (one["slot_utc"], one["files"]) == (slot, f"results/live-1/round-{number}"):
            return one
        why = "broke"
    except (OSError, ValueError) as no:
        why = "private" if isinstance(no, news.Private) else "broke"
    unsafe(folder.parents[1], why)
    try:
        word = news.word(folder)
    except news.Refused:
        word = "NOT HELD"
    word = news.outcome(folder, word).split(":")[0]
    one = news.bare("NOT HELD" if word == "HELD" else word, number, slot)
    told.write_text(json.dumps(one) + "\n", encoding="utf-8")
    return one


def rounds(live, its_plan, at):
    """Each round that was begun and is over, in the order of the plan. One that is played right now is left out. A round whose program left no
    entry behind, or none that can be read, stops all that come after it, so this comes before `stopped`."""
    every = []
    for number, slot in enumerate(its_plan["slots"], 1):
        folder = live / f"rounds/round-{number}"
        if folder.with_name(folder.name + ".begun").exists() and ((folder / "entry.json").exists() or folder.with_name(folder.name + ".told.json").exists() or at >= plan.seconds(slot) + OVER):
            every.append(judged(folder, number, slot))
    return every


def without_a_word(live, its_plan, at, told):
    """The slot whose time has come and whose round has no word yet, or None. It is made out of the rounds that are told, so a round is always one of
    the two, also when its entry is written at this very moment."""
    return next((slot for number, slot in enumerate(its_plan["slots"], 1)
                 if (live / f"rounds/round-{number}.begun").exists() and plan.seconds(slot) <= at and all(one["slot_utc"] != slot for one in told)), None)


def build(live, its_plan, at):
    every = rounds(live, its_plan, at)
    why = stopped(every, live)
    every = [one for one in every if plan.seconds(one["slot_utc"]) <= at]  # One that broke off before its moment is told from that moment on. A stop is told at once.
    over = why or at >= plan.seconds(its_plan["ends_utc"]) or every and every[-1]["slot_utc"] == its_plan["slots"][-1]
    left = without_a_word(live, its_plan, at, every)
    # Once all has ended nothing is played any more. But a stop is told at once, and the round that brought it is still counted then.
    return dict(schema=1, at_utc=plan.utc(at), state="ended" if over else "live" if signs(live, at) else "paused", stopped=why,
                lost=sum(one["result"] == "LOST" for one in every), playing=None if over else left, judging=left if over else None, rounds=every)


def check(its, old=None):
    """Raises Refused when this may not go out. With the one that is public it has to say all that that one says, and be no older."""
    if private.found(private.text_of(its)):
        raise news.Private("a private word is in it")
    slots = plan.read()["slots"]
    if type(its) is not dict or set(its) != set(KEYS) or type(its["schema"]) is not int or its["schema"] != 1:
        raise news.Refused("now.json has other fields than the page knows")
    try:
        at = plan.seconds(its["at_utc"])
    except (TypeError, ValueError):
        raise news.Refused("at_utc is no time") from None
    if its["state"] not in STATES or its["stopped"] is not None and (its["stopped"] not in WHYS or its["state"] != "ended"):
        raise news.Refused("the state or the reason of the stop is none that the page knows")
    if type(its["rounds"]) is not list:
        raise news.Refused("the rounds are no list")
    before = 0
    for one in its["rounds"]:
        news.check(one)
        number = int(one["files"].rsplit("-", 1)[1])
        if number <= before or one["slot_utc"] != slots[number - 1] or plan.seconds(one["slot_utc"]) > at:
            raise news.Refused("a round is not at its place in the plan, or its time is not there yet")
        before = number
    if its["playing" if its["state"] == "ended" else "judging"] is not None:
        raise news.Refused("a round is played after the end, or one is only judged before it")
    left = its["playing"] if its["judging"] is None else its["judging"]
    if left is not None and (left not in slots[before:] or plan.seconds(left) > at):
        raise news.Refused("the round without a word is none of the plan after the ones that have one, or its time is not there yet")
    if type(its["lost"]) is not int or its["lost"] != sum(one["result"] == "LOST" for one in its["rounds"]):
        raise news.Refused("lost is not the number of the lost rounds")
    if old is not None:
        check(old)
    if old is not None and (its["at_utc"] < old["at_utc"] or any(one not in its["rounds"] for one in old["rounds"]) or old["stopped"] not in (None, its["stopped"])):
        raise news.Refused("something that is public would be taken back")
    told = {its["playing"], its["judging"], *(one["slot_utc"] for one in its["rounds"])}
    if old is not None and {old["playing"], old["judging"]} - {None} - told:
        raise news.Refused("a crash that was public would go away without a word")


def main(words):
    if not os.environ.get("LIVE"):
        sys.exit("LIVE is not set")
    live = Path(os.environ["LIVE"])
    try:
        private.hashes()
        return program(words, live)
    except private.NoList as no:
        sys.exit(str(no))
    except news.Private as no:
        unsafe(live, "private")
        print(f"REFUSED: {no}", file=sys.stderr)
        return 2


def once(pairs):
    """An object of JSON in which no name stands twice. json.loads would show the last one alone, and all of them would go out."""
    if len(dict(pairs)) != len(pairs):
        raise ValueError("a name stands there twice")
    return dict(pairs)


def program(words, live):
    if words == ["build"]:
        its = build(live, plan.read(), time.time())
        check(its)
        # A file of its own for each run, and then in one step to its place: so nothing reads half of it, also when two run at once.
        with tempfile.NamedTemporaryFile("w", dir=live, prefix="now.json.", delete=False, encoding="utf-8", newline="\n") as new:
            new.write(json.dumps(its, indent=1) + "\n")
        os.replace(new.name, live / "now.json")
    elif words[:1] == ["check"] and len(words) in (2, 3):
        try:
            texts = [Path(path).read_text(encoding="utf-8") for path in words[1:]]
            if private.found(texts[0]):  # As it stands there, and so also in a part that json.loads does not give back.
                raise news.Private("a private word is in it")
            its, *old = [json.loads(text, object_pairs_hook=once) for text in texts]
            check(its, *old)
        except news.Private:
            raise
        except (OSError, ValueError) as error:
            print(f"REFUSED: {error if isinstance(error, news.Refused) else 'the file cannot be read'}", file=sys.stderr)
            return 2
    else:
        sys.exit(__doc__)
    print(f"{its['at_utc']} {its['state']}, {len(its['rounds'])} rounds, {its['lost']} of them lost{': ' + its['stopped'] if its['stopped'] else ''}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
