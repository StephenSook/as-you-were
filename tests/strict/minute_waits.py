#!/usr/bin/env python3
# Reads a round of minute.sh again: which echoes waited longest, over which saves, and what the machine's send queue
# allowed meanwhile.
#
#   minute_waits.py <folder of a round>
#       prints the first saves with the frames each let go, the echoes sent since the save before and the byte limit
#       of the machine's send queue just before it; the ten longest waits, each with the save it came with and the
#       saves it waited over; and the longest wait after the seventh save.
#   minute_waits.py facts <folder with rounds> <commit of the scripts>
#       writes facts.txt there: one set of facts for each folder "<number>-monitor-of-<commit>" in it.
#
# The two clocks. An echo's moments are the sender's. A save's moment is the server's, and that clock is steered while
# a round runs: its distance to the sender's moved by 0.2 s within one round. So the distance is taken again at every
# burst of echoes that comes back: a burst belongs to the save whose line lies nearest with the distance of the burst
# before, and the save's moment on the sender's clock is the moment of its burst.
import json
import sys
from pathlib import Path


def lines_of(path):
    return [line for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def read(folder):
    echoes = [json.loads(line) for line in lines_of(f"{folder}/echoes.jsonl")]
    saves = [json.loads(line) for line in lines_of(f"{folder}/saves.jsonl") if "still_us" in line]
    at = [float(line) for line in lines_of(f"{folder}/saves-at.txt")]
    if len(at) != len(saves):
        sys.exit(f"{folder}: {len(saves)} saves and {len(at)} moments")
    back = sorted({echo["back_s"] for echo in echoes if echo["back_s"] is not None})
    bursts = []
    for moment in back:
        if bursts and moment - bursts[-1][-1] <= 0.05:
            bursts[-1].append(moment)
        else:
            bursts.append([moment])
    first = [burst[0] for burst in bursts]
    rel = [moment - at[0] for moment in at]

    def apart(save):
        return sum(min(abs(b - (r + first[0] - rel[save])) for r in rel) for b in first[:4])

    distance = first[0] - rel[min(range(min(8, len(rel))), key=apart)]
    own, distances = {}, {}
    for number, burst in enumerate(first):
        save = min(range(len(rel)), key=lambda k: abs(rel[k] + distance - burst))
        own[number] = save
        distance = burst - rel[save]
        distances[save] = distance
    when = [rel[k] + distances[min(distances, key=lambda known: abs(known - k))] for k in range(len(rel))]
    in_burst = [sum(1 for echo in echoes if echo["back_s"] is not None and b[0] <= echo["back_s"] <= b[-1]) for b in bursts]
    fits = len(set(own.values())) == len(bursts) and all(in_burst[n] <= saves[own[n]]["frames_let_go"] for n in own)
    looks, linux = [], ""
    for line in lines_of(f"{folder}/queue-look.txt"):
        part = line.split()
        if part[0] == "Linux":
            linux = line
        elif len(part) >= 6 and part[0].isdigit() and part[3].isdigit():
            looks.append((int(part[0]) / 1000, int(part[3]), part[5].rstrip(";")))
    came = [echo for echo in echoes if echo["back_s"] is not None]

    def save_of(moment):
        return min(range(len(when)), key=lambda k: abs(when[k] - moment))

    # Sent more than 50 ms before a save and not come with it: the echo waited over that save.
    def over(echo):
        return [k for k in range(save_of(echo["back_s"])) if echo["sent_s"] + 0.05 < when[k]]

    late = [echo for echo in came if echo["sent_s"] > when[min(6, len(when) - 1)]]
    waits = sorted(echo["back_s"] - echo["sent_s"] for echo in came)
    return {
        "echoes": echoes, "saves": saves, "at": at, "bursts": bursts, "own": own, "when": when, "fits": fits,
        "looks": looks, "linux": linux, "came": came, "save_of": save_of, "over": over, "late": late, "waits": waits,
    }


def ms(seconds):
    return round(seconds * 1000, 1)


def show(folder):
    r = read(folder)
    saves, when, looks = r["saves"], r["when"], r["looks"]
    silent = [k + 1 for k, save in enumerate(saves) if save["frames_let_go"] and k not in r["own"].values()]
    print(f"{len(r['bursts'])} bursts, {len(saves)} saves; burst 1 is save {r['own'][0] + 1}; each burst has a save of its own that "
          f"let go at least as many frames as the burst has echoes: {r['fits']}; saves that let frames go and no echo came: {silent}")
    stood = [save["stood_us"] / 1000 for save in saves]
    print(f"the machine stood {min(stood):.1f} to {max(stood):.1f} ms in a save; {r['linux']}")
    print("save: at s, frames let go, echoes sent since the save before, stood ms | byte limit and bytes under way in the machine just before it")
    before = -1e9
    for k, save in enumerate(saves[:8]):
        sent = sum(1 for echo in r["echoes"] if before < echo["sent_s"] <= when[k])
        seen = [look for look in looks if look[0] <= r["at"][k]]
        said = f"limit {seen[-1][1]} under way {seen[-1][2]}" if seen else "no look"
        print(f"  {k + 1:2d}: {when[k]:6.2f}  {save['frames_let_go']:3d}  {sent:3d}  {save['stood_us'] / 1000:5.1f} | {said}")
        before = when[k]
    print("the ten longest waits: echo, sent at s, waited ms, came with save, saves it waited over (number: stood ms, frames let go)")
    for echo in sorted(r["came"], key=lambda echo: echo["sent_s"] - echo["back_s"])[:10]:
        k = r["save_of"](echo["back_s"])
        over = ", ".join(f"{j + 1}: {saves[j]['stood_us'] / 1000:.1f} ms, {saves[j]['frames_let_go']}" for j in r["over"](echo))
        print(f"  {echo['echo']:3d}  {echo['sent_s']:6.2f}  {ms(echo['back_s'] - echo['sent_s']):7.1f}  {k + 1:2d}  over {len(r['over'](echo))}: {over}")
    late = r["late"]
    if late:
        longest = max(late, key=lambda echo: echo["back_s"] - echo["sent_s"])
        print(f"after the seventh save the longest wait is {ms(longest['back_s'] - longest['sent_s'])} ms (echo {longest['echo']}); "
              f"echoes there that waited over a save: {sum(1 for echo in late if r['over'](echo))} of {len(late)}")
    if looks:
        limits = [look[1] for look in looks]
        print(f"byte limit in the machine: first {limits[0]}, least {min(limits)}, most {max(limits)}, last {limits[-1]}")


def facts(root, commit):
    out = []
    for folder in sorted(path for path in Path(root).iterdir() if path.is_dir() and "-monitor-of-" in path.name):
        number, monitor = folder.name.split("-monitor-of-")
        r = read(folder)
        run = f"bash tests/strict/minute.sh run <n> <folder of the monitor built from {monitor}> <out>, read again by tests/strict/minute_waits.py"
        waits, late, limits = r["waits"], r["late"], [look[1] for look in r["looks"]]
        after = max(echo["back_s"] - echo["sent_s"] for echo in late)
        with_theirs = sum(1 for echo in late if not r["over"](echo))

        def fact(name, value, unit, n, worst):
            out.append("FACT " + json.dumps({"id": f"minute-waits-1-{number}-{name}", "value": value, "unit": unit, "n": n,
                                            "worst": worst, "commit": commit, "run": run}))

        fact("back", len(r["came"]), "of the echoes sent in a minute came back, ten a second, one save a second", len(r["echoes"]), len(r["came"]))
        fact("limit", limits[0], "bytes was the limit of the machine's send queue when the minute began; worst is the most it reached",
             len(limits), max(limits))
        fact("longest", ms(waits[-1]), "ms an echo waited for its answer at the longest, one save a second",
             len(waits), ms(waits[-1]))
        fact("middle", ms(waits[len(waits) // 2]), "ms an echo waited for its answer, middle, one save a second", len(waits), ms(waits[-1]))
        fact("after-seven", ms(after), "ms an echo waited at the longest that was sent after the seventh save", len(late), ms(after))
        fact("with-its-save", with_theirs, "of the echoes sent after the seventh save came back with the first save that began more than 50 ms after them",
             len(late), with_theirs)
    Path(root, "facts.txt").write_text("\n".join(out) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(out)} facts")


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "facts":
        facts(sys.argv[2], sys.argv[3])
    elif len(sys.argv) == 2:
        show(sys.argv[1])
    else:
        sys.exit("minute_waits.py <folder of a round> | facts <folder with rounds> <commit of the scripts>")
