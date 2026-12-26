#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""What became of the visitors of crowd.py, from the raw files alone.

  crowd_count.py <folder of loop.py> <folder of crowd.py>

A stream was open at a panic when its answer had begun before that. For each stream and each such panic it is one of these:

  held      the link that the machine sent for this panic came within 60 s and leads to the one before, by SHA-256. No line is missing,
            and the visitor noticed the crash
  beside    the answer began less than half a second before the panic, or the visitor went less than half a second after it. The
            machine may have him as one who was not there. His stream still has to be alive after that, as every other one
  LOST      everything else

Whoever goes by himself does it in the moment in which the next line came, and never while nothing comes. So he shows with his last act
that he was not lost, and a stream that is silent or broken can not end as `left`. One that ended in any other way before the loop was
over is LOST, whatever the servers did at that moment, and so is one without a line at the end.

A visitor without the beginning of an answer had no connection yet when he asked while no answer could come: after the panic and before
the loop heard the machine again. He is `in vain` and shown, also when what he got was an error of the proxy. So is one who was told
that all places are taken, as `no place`. Whoever asked at any other time and got nothing is LOST.

The panics are those that the loop wrote down when they came. The servers' own consoles have to show as many, and each has to have
come to both listeners of the consoles.

Exit code: 0 when none was lost and each panic was heard, 1 when not, 2 when the files say too little for a count."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import statistics
import sys

PLANTED = "Kernel panic - not syncing: sysrq triggered crash"
# In seconds. So long a link may take after its panic. A crash that a stream noticed for less was not one under this machine, or
# something is not understood. So old the last line of a stream may be when the loop is over. And so close to a panic the clocks of
# the machine and of this computer may not agree on what was before it.
LINKED, NOTICED, FRESH, NEAR = 60, 0.6, 5, 0.5


def lines(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def panics_of(folder):
    """When the servers panicked and when the loop heard the machine again, when it was over, and how many panics the consoles show."""
    steps, panics = lines(folder / "steps.jsonl"), []
    for step in steps:
        if step["what"] == "the server panicked":
            panics.append((step["at"], float("inf")))
        elif step["what"] == "the machine answers":
            panics[-1] = (panics[-1][0], panics[-1][0] + step["after_ms"] / 1000)
    over = next((step["at_utc"] for step in steps if step["what"].startswith(("ended ", "stopped "))), None)
    shown = sum((folder / f"console-{name}.txt").read_text(errors="replace").count(PLANTED) for name in "AB")
    return panics, over, shown


def judge(events, panics, over):
    """What became of one visitor: "in vain", "no place" or "too late", or for each panic of his stream its word, its silence and what is wrong."""
    asked, end = events[0]["at"], events[-1]
    opened = next((e["at"] for e in events if e["what"] == "opened"), None)
    if opened is None:
        if end.get("code") == 503:
            return "no place"
        if over is not None and asked > over:
            return "too late"
        if any(at <= asked < back for at, back in panics):
            return "in vain"
        return [(asked, "LOST", None, f"he got no answer: {end.get('why') or end.get('code') or 'none came'}")]
    last = end.get("last", 0)
    links = [e for e in events if e["what"] == "link"]
    gaps = [(e["since"], e["since"] + e["s"]) for e in events if e["what"] == "gap"]
    out = []
    for at, _ in panics:
        if not opened < at < end["at"]:
            continue
        silence = max((b - a for a, b in gaps if a <= at + 1 and b >= at), default=None)
        before = next((e for e in reversed(links) if e["at"] <= at), None)
        link = next((e for e in links if at < e["at"] < at + LINKED), None)
        if link and before:
            if link["survived"] != before["survived"] + 1 or hashlib.sha256(bytes.fromhex(link["link"])).hexdigest() != before["link"]:
                out.append((at, "LOST", silence, "its link does not lead to the one before"))
            elif silence is None or silence < NOTICED:
                out.append((at, "LOST", silence, "it noticed nothing of the crash"))
            else:
                out.append((at, "held", silence, None))
        elif at - opened < NEAR or end["what"] == "left" and end["at"] - at < NEAR:
            out.append((at, "beside", silence, None))
        else:
            out.append((at, "LOST", silence, end.get("why") or f"no link came for {LINKED} s. Its last line is from {last - at:.1f} s after the panic"))
    # Whoever left did it with a line in his hand. All others have to be there until the loop was over, and to have heard something then.
    alive = end["at"] - last < NEAR if end["what"] == "left" else over is not None and end["at"] >= over and last > over - FRESH
    if not alive and not any(word == "LOST" for _, word, _, _ in out):
        out.append((end["at"], "LOST", None, end.get("why") or "no line came any more"))
    return out


def count(loop, crowd):
    panics, over, shown = panics_of(loop)
    streams = {}
    for e in lines(crowd / "streams.jsonl"):
        streams.setdefault(e["visitor"], []).append(e)
    if not panics or not streams:
        raise ValueError("there was no panic, or no visitor")
    judged = {me: judge(events, panics, over) for me, events in streams.items()}
    without = Counter(one for one in judged.values() if isinstance(one, str))
    judged = {me: one for me, one in judged.items() if not isinstance(one, str)}
    faults, table = [f"visitor {me}, {at:.3f}: {why}" for me, one in judged.items() for at, word, _, why in one if word == "LOST"], []
    told = lines(crowd / "consoles.jsonl")
    ears = {e["own"] for e in told}
    for n, (at, _) in enumerate(panics, 1):
        its = [(word, silence) for one in judged.values() for then, word, silence, _ in one if then == at]
        words, silences = Counter(word for word, _ in its), sorted(silence for word, silence in its if word == "held")
        heard = {}
        for e in told:
            if e["what"] == "line" and PLANTED in e["text"] and at - 1 < e["at"] < at + 30:
                heard.setdefault(e["own"], round(e["at"] - at, 3))
        if len(heard) != len(ears) or not ears:
            faults.append(f"panic {n} came to {len(heard)} of {len(ears)} listeners of the consoles")
        table.append(dict(panic=n, at=at, open=len(its), held=words["held"], beside=words["beside"], lost=words["LOST"],
                          silence_s=[round(one, 2) for one in (silences[0], statistics.median(silences), silences[-1])] if silences else None, heard_s=sorted(heard.values())))
    if shown != len(panics):
        faults.append(f"the consoles show {shown} panics, and the loop wrote down {len(panics)}")
    new = lines(crowd / "newcomers.jsonl")
    return dict(panics=len(panics), streams=len(judged), lost=sum(any(word == "LOST" for _, word, _, _ in one) for one in judged.values()),
                held=sum(row["held"] for row in table), beside=sum(row["beside"] for row in table), through_all=sum([word for _, word, _, _ in one] == ["held"] * len(panics) for one in judged.values()),
                no_stream=without, newcomers=Counter(str(e["code"]) for e in new), slowest_newcomer_s=max((e["s"] for e in new if e["code"] == 200), default=None), listeners=len(ears)), table, faults


def main(loop, crowd):
    try:
        sums, table, faults = count(Path(loop), Path(crowd))
    except (OSError, ValueError, KeyError, IndexError) as error:
        print(f"NO COUNT: {type(error).__name__}: {error}")
        return 2
    for row in table:
        print(json.dumps(row))
    print(json.dumps(sums))
    for fault in faults[:50]:
        print(f"FAULT: {fault}")
    print(f"{'LOST' if sums['lost'] else 'FAULT' if faults else 'HELD'}: {sums['streams']} streams, {sums['panics']} panics, {sums['held']} times a stream went through one, {sums['through_all']} went through all, {sums['lost']} lost")
    return 1 if faults else 0


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    sys.exit(main(*sys.argv[1:]))
