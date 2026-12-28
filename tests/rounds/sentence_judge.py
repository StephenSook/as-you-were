# SPDX-License-Identifier: Apache-2.0
"""Did the language model's answer go on through the crash of its server? Read from what sentence.py wrote down, and from
nothing else (results/sentence/PLAN.md).

  sentence_judge.py <folder>          the verdict of a round with a crash: WENT ON, STOPPED, or NOT AS EXPECTED
  sentence_judge.py --trial <folder>  the trial without a crash: are the two answers the same, how fast came they, and the
                                      longest pause

WENT ON needs all four points of the plan: one connection to the end mark, the same start of the machine and of its program,
no pause beyond the bound but the one across the crash, and the text of the answer the same as that of the question asked again
after the round. STOPPED is the control's end: the connection was reset or fell silent before the end mark. Exit 0 when the
verdict is the one that the round has to have (--takeover in meta: WENT ON; else STOPPED), 1 when not, 2 when the files do not
say enough."""
import gzip
import json
from pathlib import Path
import sys

BOUND_NS = 2_000_000_000  # no pause but the one across the crash may be this long or longer: from the trial (PLAN.md)
# The second plan (PLAN-2.md): the pieces come at the trial's pace again once ten pauses in a row are shorter than this.
PACE_NS, PACE_COUNT = 250_000_000, 10


def rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()] if path.exists() else []


def body(raw):
    """The body of one HTTP answer, with chunks put together if it came in chunks. What was cut off is left as it came."""
    head, _, rest = raw.partition(b"\r\n\r\n")
    if b"transfer-encoding: chunked" not in head.lower():
        return rest
    out = b""
    while rest:
        size, sep, rest = rest.partition(b"\r\n")
        if not sep:
            break
        try:
            n = int(size.split(b";")[0], 16)
        except ValueError:
            break
        if n == 0:
            break
        out, rest = out + rest[:n], rest[n + 2:]
    return out


def events(raw):
    """The events of the stream, each a dict, in order; and whether the last one is the end mark."""
    said = []
    for line in body(raw).split(b"\n"):
        if line.startswith(b"data: "):
            try:
                said.append(json.loads(line[6:]))
            except ValueError:
                pass  # one that was cut off at the end
    return said, bool(said) and said[-1].get("stop") is True


def text(said):
    return "".join(str(event.get("content", "")) for event in said)


def received(folder, name):
    """The bytes that came, as sentence.py wrote them, or packed with gzip as they lie in results/."""
    if (folder / f"{name}.bin").exists():
        return (folder / f"{name}.bin").read_bytes()
    if (folder / f"{name}.bin.gz").exists():
        return gzip.decompress((folder / f"{name}.bin.gz").read_bytes())
    return b""


def answer(folder, name):
    raw = received(folder, name)
    said, ended = events(raw)
    pieces = [row for row in rows(folder / "pieces.jsonl") if row.get("answer") == name]
    times = [row["t_ns"] for row in pieces if "t_ns" in row]
    asked = next((row["asked_ns"] for row in pieces if "asked_ns" in row), None)
    end = next((row for row in pieces if "end_ns" in row), {})
    return dict(said=said, ended=ended, text=text(said), times=times, asked=asked, end=end)


def pauses(asked, times):
    """Each pause from the question to the first piece and between two pieces: (begin, end)."""
    marks = ([asked] if asked is not None else []) + times
    return [(a, b) for a, b in zip(marks, marks[1:])]


def trial(folder):
    first, second = answer(folder, "first"), answer(folder, "second")
    same = first["text"] == second["text"] and first["ended"] and second["ended"] and first["text"] != ""
    lines = [f"two answers of {len(first['said'])} and {len(second['said'])} events, both with their end mark: "
             f"{first['ended'] and second['ended']}; the same text: {same}"]
    for name, one in (("first", first), ("second", second)):
        gaps = [b - a for a, b in pauses(None, one["times"])]
        span = (one["times"][-1] - one["times"][0]) / 1e9 if len(one["times"]) > 1 else 0
        lines.append(f"{name}: {len(one['said'])} events in {span:.1f} s, the longest pause between two pieces "
                     f"{max(gaps) / 1e6 if gaps else 0:.0f} ms")
    return same, lines


def across_the_order(gaps, order, notes):
    """3 of the first plan: the longest pause lies across the moment of the order to crash, and every other one is shorter
    than the bound. That moment is the order's, which came some tenths of a second before the panic (results/sentence)."""
    across = [g for g in gaps if g[0] <= order <= g[1]]
    longest = max(gaps, key=lambda g: g[1] - g[0]) if gaps else None
    others = [g for g in gaps if g not in across]
    over = [g for g in others if g[1] - g[0] >= BOUND_NS]
    no_gap = bool(across) and longest in across and not over
    silence = (across[0][1] - across[0][0]) / 1e9 if across else None
    notes.append(f"3. no gap beyond the silence: {no_gap} (the pause across the crash {silence} s, "
                 f"{len(over)} other pauses of {BOUND_NS / 1e9:.1f} s or more)")
    return no_gap


def paced(asked, times, panic):
    """3 of the second plan: whether it holds, the silence in s, and how many other pauses reach the bound."""
    marks = ([asked] if asked is not None else []) + times
    before = [t for t in marks if t <= panic]
    if not before:
        return False, None, 0
    last = before[-1]
    after = [t for t in times if t > panic]
    resume = None
    for i, t in enumerate(after):
        following = [b - a for a, b in zip(after[i:], after[i + 1:i + 1 + PACE_COUNT])]
        if len(following) == PACE_COUNT and all(g < PACE_NS for g in following):
            resume = t
            break
    if resume is None:
        return False, None, 0
    over = sum(1 for a, b in zip(marks, marks[1:]) if (b <= last or a >= resume) and b - a >= BOUND_NS)
    return over == 0, (resume - last) / 1e9, over


def verdict(folder):
    meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
    crash = {}
    for row in rows(folder / "crash.json"):
        crash.update(row)
    if "order_ns" not in crash:
        return "NO RESULT", ["no order to crash was given"], meta
    got, again = answer(folder, "answer"), answer(folder, "again")
    wire = {row["when"]: row["found"] for row in rows(folder / "wire.jsonl") if row.get("answer") == "answer"}
    looks = {row["when"]: row for row in rows(folder / "machine.jsonl")}
    order = crash["order_ns"]
    notes = []
    # 1. One connection to the end mark, and the caller's Linux had it before the crash and after it.
    before, after = wire.get("before") or [], wire.get("after") or []
    one = got["ended"] and not got["end"].get("error") and bool(before) and bool(after) and \
        [(x["socket"], x["port"], x["to_port"]) for x in before] == [(x["socket"], x["port"], x["to_port"]) for x in after]
    notes.append(f"1. one connection to the end mark: {one} (end mark {got['ended']}, error {got['end'].get('error')})")
    # 2. The same start of the machine and of its program.
    b, a = looks.get("before", {}), looks.get("after", {})
    same = bool(b.get("boot")) and b.get("boot") == a.get("boot") and bool(b.get("pids")) and b.get("pids") == a.get("pids")
    notes.append(f"2. the same start of the machine and of its program: {same}")
    gaps = pauses(got["asked"], got["times"])
    if meta.get("plan", 1) == 2:
        # 3 of the second plan: the silence lasts from the last piece before the panic that the console showed to the first
        # piece from which on the pieces come at the trial's pace again; every other pause is shorter than the bound.
        if "panic_ns" not in crash:
            return "NO RESULT", ["the console showed no panic line"], meta
        no_gap, silence, over = paced(got["asked"], got["times"], crash["panic_ns"])
        notes.append(f"3. no gap beyond the silence: {no_gap} (the silence {silence if silence is None else round(silence, 3)} s "
                     f"from the last piece before the panic, {over} other pauses of {BOUND_NS / 1e9:.1f} s or more)")
    else:
        no_gap = across_the_order(gaps, crash["order_ns"], notes)
    # 4. Nothing missing: the same text as the question asked again after the round.
    full = got["ended"] and again["ended"] and got["text"] != "" and got["text"] == again["text"]
    notes.append(f"4. nothing missing: {full} ({len(got['said'])} events, asked again: {len(again['said'])}, end mark "
                 f"{again['ended']})")
    if one and same and no_gap and full:
        return "WENT ON", notes, meta
    if not got["ended"]:
        return "STOPPED", notes + [f"the answer stopped after {len(got['said'])} events: {got['end'].get('error')}"], meta
    return "NOT AS EXPECTED", notes, meta


def main(argv):
    if len(argv) == 2 and argv[0] == "--trial":
        same, lines = trial(Path(argv[1]))
        print(*lines, sep="\n")
        return 0 if same else 1
    if len(argv) != 1:
        print(__doc__)
        return 2
    folder = Path(argv[0])
    try:
        said, notes, meta = verdict(folder)
    except (OSError, ValueError, KeyError) as e:
        print(f"NO RESULT: {type(e).__name__}: {e}")
        return 2
    print(said, *notes, sep="\n")
    if said == "NO RESULT":
        return 2
    want = "WENT ON" if meta.get("takeover") else "STOPPED"
    return 0 if said == want else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
