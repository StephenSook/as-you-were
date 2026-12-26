"""What a round of play.sh shows.

  judge.py <folder>            the reasons against it, and the numbers of each connection
  judge.py table <folder>...   one line for each round

A round passes when the crash was a real one that the second Linux took over, all eleven connections go on in the same machine
without an error, nginx answered over the connection that it had kept, and no packet was sent that the design does not allow.
How long the far ends waited is no reason: it is what is compared between rounds with the switch on and off."""
import itertools
import json
import re
import statistics
import sys
from pathlib import Path

# A message may come this long after the machine answers again: 1.75 s of listening, and what the clocks of this look add.
LATEST = 2.0


def read(folder):
    told = json.loads((folder / "told.json").read_text())
    packets = [json.loads(line) for line in (folder / "packets.jsonl").read_text().splitlines()]
    facts = dict(line.split("=", 1) for line in (folder / "facts.txt").read_text().splitlines() if "=" in line)
    return told, packets, facts


def waited(end, told):
    """How long after the machine was there again the last word from before or in the silence was answered."""
    late = [done - told["back"] for begin, done in end["waits"] if begin < told["back"]]
    return max(late) if late else None


def newer(one, other):
    """TCP's numbers go round: whether `one` is behind `other`."""
    return 0 < (one - other) % (1 << 32) < 1 << 31


def stands(port, told, packets):
    """Could a message help this far end? What it had unanswered when the machine's first word after the crash came:
      nothing    nothing
      own ack    that word, or a later one before the far end repeated, confirms it: the machine had got it without us
      own repeat the same, but only because the far end had just repeated it by itself: a machine that is silent until then
      told       the same, but a message came before that repeat: the machine's word had not reached us
      open       that word does not confirm it: only this kind can show a gain. With the time until the far end repeated it
    and the time of that word, counted from when the machine answered again."""
    middle, back = (told["dead"] + told["back"]) / 2, told["back"]
    mine = [one for one in packets if one.get("port") == port]
    ours = lambda one: one["flags"] == 16 and one["size"] == 0 and one["id"] == 0
    confirmed = None
    for one in mine:
        if one["comes"] and one["at"] <= middle and (confirmed is None or newer(one["ack"], confirmed)):
            confirmed = one["ack"]
    words = [one for one in mine if one["comes"] and one["at"] > middle and not ours(one)]
    if confirmed is None: # it was quiet before: then all that it has said since is unanswered
        confirmed = next((one["seq"] for one in mine if not one["comes"] and one["size"] and one["at"] > told["dead"]), None)
    if confirmed is None or not words:
        return "no word", None, None
    word = words[0]
    tries = [one["at"] for one in mine if not one["comes"] and one["size"] and one["seq"] == confirmed]
    before = [at for at in tries if at < word["at"]]
    if not before:
        return "nothing", None, word["at"] - back
    if newer(word["ack"], confirmed):
        by_itself = max(before) > back - 0.05 and word["at"] - max(before) < 0.05
        message = any(one.get("icmp") and one["quotes"][0] == port and middle < one["at"] <= max(before) for one in packets)
        return ("told" if by_itself and message else "own repeat" if by_itself else "own ack"), None, word["at"] - back
    again = min((at for at in tries if at > word["at"]), default=None)
    if any(newer(one["ack"], confirmed) and (again is None or one["at"] < again) for one in words):
        return "own ack", None, word["at"] - back
    return "open", again - word["at"] if again else float("inf"), word["at"] - back


def alone(port, told, packets):
    """When a far end would have repeated by itself, had it heard nothing. TCP doubles its wait each time, so the last wait that
    is seen before the machine was back gives the next one. Counted from when the machine answered again. None: too few repeats."""
    middle, back = (told["dead"] + told["back"]) / 2, told["back"]
    mine = [one for one in packets if one.get("port") == port]
    confirmed = None
    for one in mine:
        if one["comes"] and one["at"] <= middle and (confirmed is None or newer(one["ack"], confirmed)):
            confirmed = one["ack"]
    tries = [one["at"] for one in mine if not one["comes"] and one["size"] and one["seq"] == confirmed and one["at"] < back]
    return None if len(tries) < 3 else tries[-1] + 2 * (tries[-1] - tries[-2]) - back


def when(folder):
    """What the second Linux wrote down, in ms from the panic: told of its machines (no program for the network has begun yet),
    the network is there, the machine goes on."""
    lines = (folder / "steps.txt").read_text().splitlines()
    return [next((int(line.split()[0]) for line in lines if words in line and line.split()[0].isdigit()), None)
            for words in ("the worker is told of", "the network is there", "goes on")]


def judge(folder):
    told, packets, facts = read(folder)
    lines, wrong = [], []
    switch, back = facts["switch"], told["back"]
    crash, steps, said = ((folder / name).read_text() for name in ("crash.txt", "steps.txt", "net-nudge.txt"))
    if "Kernel panic - not syncing: sysrq triggered crash" not in crash:
        wrong.append("no planted panic is on the console")
    if facts["boot_before"] == facts["boot_after"] or facts["vmcore"] != "yes":
        wrong.append("it is not the second Linux that runs after the crash")
    for step in ("the network is there", "goes on"):
        if step not in steps:
            wrong.append(f"steps.txt does not say `{step}`")
    if len(told["ends"]) != 11:
        wrong.append(f"{len(told['ends'])} connections instead of 11")
    lives = {life for end in told["ends"] for life in end["lives"]} | {one["body"]["life"] for one in told["web"] if one["status"] == 200}
    if lives != {facts["life"]}:
        wrong.append(f"the words {sorted(lives)} are not the one of the machine, {facts['life']}")

    allowed = {end["port"] for end in told["ends"]}
    kept = [one["body"]["port"] for one in told["web"] if one["status"] == 200]
    allowed |= {int(port) for port in kept}
    messages = [one for one in packets if one["comes"] and one.get("icmp") == [3, 1]]
    others = [one for one in packets if one["comes"] and "icmp" in one and one["icmp"] != [3, 1]]
    if others:
        wrong.append(f"{len(others)} other ICMP messages came: {others[0]['icmp']}")
    count = {}
    for one in messages:
        port = one["quotes"][0]
        count[port] = count.get(port, 0) + 1
        if one["at"] - back > LATEST:
            wrong.append(f"a message for {port} came {one['at'] - back:.3f} s after the machine was there")
        # It has to quote what the far end sent and still waits for: RFC 6069 counts no other.
        if not any(p.get("port") == port and not p["comes"] and p["seq"] == one["quotes"][2] for p in packets) and port in allowed:
            lines.append(f"  the number in a message for {port} is of no packet that is seen here (an idle connection has none)")
    if strange := set(count) - allowed:
        wrong.append(f"messages for connections that are none of these: {sorted(strange)}")
    if any(number > 3 for number in count.values()):
        wrong.append(f"more than three messages for one connection: {count}")
    # Linux gives an ACK of its own connections a number (id), and raise-net's have none.
    acks = [one for one in packets if one["comes"] and one.get("flags") == 16 and one["size"] == 0 and one["id"] == 0]
    said_again = {port: sum(one["port"] == port for one in acks) for port in {one["port"] for one in acks}}
    if any(number > 4 for number in said_again.values()) or set(said_again) - allowed:
        wrong.append(f"more than four ACKs for one connection, or for one that is none of these: {said_again}")
    if switch == "off" and acks:
        wrong.append(f"{len(acks)} ACKs without a number with the switch off")
    stood = []
    for one in messages:
        after = [p["at"] for p in packets if p["comes"] and p.get("port") == one["quotes"][0] and p["flags"] & 16 and p["at"] >= one["at"]]
        stood.append((min(after) - one["at"]) * 1000 if after else float("inf"))
    if stood:
        lines.append(f"  {len(messages)} messages, {len(acks)} ACKs; until the next ACK came: middle {statistics.median(stood):.3f}, most {max(stood):.3f} ms")
    if switch == "off" and messages:
        wrong.append(f"{len(messages)} messages with the switch off")
    if switch != "off" and not messages:
        wrong.append("no message with the switch on")
    resets = [one for one in packets if one.get("port") in allowed and one.get("flags", 0) & 4]
    if resets:
        wrong.append(f"{len(resets)} resets, the first {'from the machine' if resets[0]['comes'] else 'from the far end'}, {resets[0]['at'] - back:.3f} s after")

    waits, kinds = {"both": [], "asks": []}, []
    for end in told["ends"]:
        late = waited(end, told)
        if end["error"] or end["wrong"] or end["note"]:
            wrong.append(f"{end['kind']} {end['port']}: error {end['error']}, {end['wrong']} out of order, its note says {end['note']}")
        if end["kind"] == "silent":
            begin, done = end["waits"][-1] if end["waits"] else (0, 0)
            if begin < back:
                wrong.append("the silent connection was not answered at the end")
            lines.append(f"  silent {end['port']}: answered in {(done - begin) * 1000:.1f} ms at the end, {count.get(end['port'], 0)} messages")
            continue
        if late is None or not any(begin > back for begin, _ in end["waits"]):
            wrong.append(f"{end['kind']} {end['port']}: nothing that was said before the machine was there again, or after it, was answered")
            continue
        waits[end["kind"]].append(late)
        kind, gap, word = stands(end["port"], told, packets)
        by_itself = alone(end["port"], told, packets)
        kinds.append((kind, gap, late, word, by_itself))
        lines.append(f"  {end['kind']} {end['port']}: {late:.3f} s more than the machine was away, {count.get(end['port'], 0)} messages; "
                     f"{kind}{f', the machine spoke at {word:.3f}' if word is not None else ''}{f', repeated {gap:.3f} s after that' if gap is not None else ''}"
                     f"{f', by itself it would have at {by_itself:.3f}' if by_itself is not None and kind != 'own ack' else ''}")

    if facts["nginx"] == "yes":
        after = told["web"][-1]
        lines.append(f"  nginx: status {after['status']} in {after['took'] * 1000:.1f} ms, connections {kept}")
        # A connection without a question on its way hears no message, and then nothing could go wrong with it.
        (question,) = told.get("during") or [None]
        if not question or not told["dead"] < question["at"] < back:
            wrong.append("nginx had no question on its way while the machine was away")
        elif question["status"] != 200 or question["body"]["port"] not in kept:
            wrong.append(f"the question on its way through nginx got {question['status']} {str(question['body'])[:120]}")
        else:
            port = question["body"]["port"]
            kind, _, word = stands(port, told, packets)
            lines.append(f"  the question on its way through nginx: 200, {question['at'] + question['took'] - back:.3f} s after the machine was there, "
                         f"{count.get(port, 0)} messages; {kind}{f', the machine spoke at {word:.3f}' if word is not None else ''}")
        if len(told["web"]) != 4 or any(one["status"] != 200 for one in told["web"]):
            wrong.append(f"nginx did not answer 200 each time: {[one['status'] for one in told['web']]}")
        elif len(set(kept)) != 1:
            wrong.append(f"nginx did not go on with the connection that it had kept: {kept}")
        errors = (folder / "nginx-errors.txt").read_text().strip()
        if errors:
            wrong.append(f"nginx wrote an error: {errors.splitlines()[-1][:200]}")
    counted = re.findall(r'^\{"nudge".*$', said, re.MULTILINE)
    lines.append("  raise-net nudge: " + (counted[-1] if counted else "it did not run"))
    if (switch != "off") != bool(counted):
        wrong.append(f"the switch says {switch}, and raise-net nudge ran {len(counted)} times")
    away = back - told["dead"]
    could = sorted(one[1] for one in kinds if one[0] == "open")
    names = ", ".join(f"{sum(one[0] == kind for one in kinds)} {kind}" for kind in ("open", "told", "own ack", "own repeat", "nothing", "no word"))
    lines.append(f"  of the ten: {names}. " + (f"After the machine's word the open ones repeated: middle {statistics.median(could):.3f}, last {could[-1]:.3f} s"
                                               if could else "THIS ROUND CANNOT SHOW A GAIN"))
    return switch, away, waits, sum(count.values()), lines, wrong, kinds


def chance(some, others):
    """How often a random division of these numbers has sums of ranks as far from the middle as this one: both ways, exact."""
    whole = [*some, *others]
    rank = [sum(other < one for other in whole) + (sum(other == one for other in whole) + 1) / 2 for one in whole]
    middle = len(some) * (len(whole) + 1) / 2
    far = abs(sum(rank[:len(some)]) - middle)
    sums = [abs(sum(chosen) - middle) for chosen in itertools.combinations(rank, len(some))]
    return sum(one >= far - 1e-9 for one in sums) / len(sums)


def compare(rounds):
    """What PLAN.txt asks of all rounds together."""
    split = {name: [one for one in rounds if (one[0] != "off") == (name == "on")] for name in ("off", "on")}
    for name, some in split.items():
        # A far end whose next repeat came by itself shows whether the forecast holds; one that was told shows what it gained.
        open_ones = [one for played in some for one in played[4] if one[0] == "open" and one[4] is not None]
        early = [one[4] - (one[3] + one[1]) for one in open_ones]
        if early:
            print(f"switch {name}: {len(early)} open far ends repeated earlier than by themselves: least {min(early):.3f}, middle {statistics.median(early):.3f}, most {max(early):.3f} s")
        print(f"switch {name}: {sum(not any(one[0] in ('open', 'told') for one in played[4]) for played in some)} of {len(some)} rounds could not show a gain, {sum(played[1] for played in some)} failed")
    if all(split.values()):
        for what, value in (("before a program for the network begins", lambda one: one[2]), ("from there until the machine goes on", lambda one: one[3] - one[2])):
            off, on = ([value(one) for one in split[name]] for name in ("off", "on"))
            print(f"ms {what}: off {sorted(off)}, on {sorted(on)}, by chance in {chance(on, off):.3f} of all divisions")


def main(words):
    if words[0] == "table":
        rounds = []
        for folder in map(Path, words[1:]):
            switch, away, waits, messages, _, wrong, found = judge(folder)
            cells = [f"{kind} {statistics.median(late):.3f} (most {max(late):.3f})" for kind, late in waits.items() if late]
            could = sorted(one[1] for one in found if one[0] == "open")
            begun, there, goes = when(folder)
            rounds.append((switch, bool(wrong), begun, goes, found))
            gain = f"{len(could):2} open, repeated after {statistics.median(could):.3f} (last {could[-1]:.3f})" if could else " 0 open: cannot show a gain"
            print(f"{folder.name:12} {switch:5} away {away:.3f} s; {gain}; waited more: {', '.join(cells)}; ms from the panic: told {begun}, network {there}, goes on {goes}; messages {messages:2}  {'FAIL' if wrong else 'PASS'}")
        compare(rounds)
        return 0
    switch, away, _, messages, lines, wrong, _ = judge(Path(words[0]))
    print(f"switch {switch}, the machine did not answer for {away:.3f} s, {messages} messages in all")
    print(*lines, *(f"  WRONG: {why}" for why in wrong), sep="\n")
    print("FAIL" if wrong else "PASS", f"({len(wrong)} wrong)")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
