"""Ask both judges again about every kept crash of a folder, and write down what they say.

again.py results/vx            writes results/vx/again.txt, with a FACT line for each number that a text may name
again.py results/vx --check    fails when that file differs from what the raw files say

Every order to crash counts, also one after which the server never came back or the caller broke off: then the machine
did not go on. It went on only if both judges say PASS, run.py saw the crash reach it, and nobody helped by hand.
One number is of one kind of server, one virtax, one build and one commit.

A crash that was set aside as results/superseded/vx-... is asked about too. Without those the count would only have what
went well. One whose files are of an older form is named, but no number is made from it: the judges cannot decide it.

run.py writes each order to crash into a list before it gives it (results/orders.jsonl on the computer that gives it).
Those lists belong into this folder as orders.jsonl, one after the other. An order without its files counts as a machine
that did not go on, and from form 6 on a crash that is not in the list is an error.

again.py --ended <list of orders> <run> <what was said> <when it began> <folder of the run>
is for next.sh, when a round has no result because the computer under the server had no memory left. It puts that into the
list, but only if the kernel of that computer says that it ended the server of this very round or its caller. Those lines
go into the folder as kernel.txt, without the name of the computer. Another program that it ended in that minute is no
reason, and nothing is written about it.

With our build such a crash counts all the same, as one after which the machine did not go on, whatever the judges say. It
can have been lost before the kernel ended the server, and nothing here can tell the two apart. One of virtax alone is
named and is in no number: else it would be a point for us.
"""
from collections import namedtuple
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import tempfile

if __package__:
    from . import record
    from .judge import OLDEST, read
    from .run import observed
else:
    import record
    from judge import OLDEST, read
    from run import observed

# The server's own system starts the storage server anew four to six seconds after the crash. Only a caller that asked
# for work until then can say how long that took.
UNTIL = 6000
KINDS = {"qemu": "a virtual server", "metal": "a real server"}
# The kernel's own line about a program that it ended for lack of memory, as journalctl -o short-iso shows it.
KILLED = re.compile(r"^(\d{4}-\S+) (?:\S+ )?(kernel: oom-kill:.*,pid=(\d+),.*)$", re.M)

# What a run did with one order to crash: the line of its plan, its line in rounds.jsonl if it got that far, and the
# name of the round's own on the server's console.
Crash = namedtuple("Crash", "name folder trial row event ordered")
# The names that a run can have, of run.py and of stock.py.
RUN = re.compile("[a-z0-9][a-z0-9-]{0,39}")


def one_line(widths, cells):
    """A line of a table. What stands in it can come from somebody else's files, and tests/facts.py takes each line of
    again.txt that begins with FACT for a number of ours. So one line stays one line, by what Python takes for its end."""
    line = " ".join(f"{'-' if c is None else c:<{w}}" for c, w in zip(cells, widths, strict=True))
    if line.splitlines() != [line]:
        raise ValueError(f"this is no line of a table: {line!r}")
    return line


def waits(folder, silence):
    """How long each request for work took that was sent after the machine was back: (sent after the crash, took) in ms."""
    crash, = [e["t_ms"] for e in record.rows(folder / "events.jsonl") if e["step"] == "panic"]
    answers = {a["count"]: a["t_ms"] for a in record.rows(folder / "guest.jsonl")}
    times = sorted(answers.values())
    # An answer that was on its way in the crash can come after it, so the machine is back at the end of the silence.
    back, = [t for before, t in zip(times, times[1:]) if t - before == silence and t > crash]
    asked = [(q["t_ms"], answers[q["count"]]) for q in record.rows(folder / "caller.jsonl")
             if q["op"] == "work" and q["count"] in answers]
    return [(sent - crash, t - sent) for sent, t in asked if sent >= back]


def runs(root):
    """Each run of run.py that is kept, by its name. It has a star when it was set aside."""
    here = {folder.parent.name: folder for folder in root.glob("*/judged")}
    before = f"{root.name}-"
    there = {folder.parent.name.removeprefix(before) + "*": folder
             for folder in (root.parent / "superseded").glob(f"{before}*/judged")}
    strange = [name for name in here | there if not RUN.fullmatch(name.removesuffix("*"))]
    if strange:
        raise ValueError(f"{root}: {strange[0]!r} is no name of a run")
    return sorted((here | there).items())


def crashes(name, run):
    """The crashes of a run, and those of its plan that it did not get to. A file that broke off is read as far as it goes."""
    plan, wrote = json.loads((run / "cases.json").read_text()), read(run / "rounds.jsonl")[0]
    planned = {f"{t['round']}-{t['case']}": t for t in plan if t["case"] == "panic"}
    done = {f"{r['round']}-{r['case']}": r for r in wrote if r["case"] == "panic"}
    kept = {folder.name: folder for folder in run.glob("*-panic")}
    if not kept.keys() | done.keys() <= planned.keys() or not done.keys() <= kept.keys():
        raise ValueError(f"{run}: its plan, its rounds.jsonl and its folders do not fit together")
    found = []
    for folder, trial in planned.items():
        label = name if len(planned) == 1 else f"{name.rstrip('*')}.{trial['round']}{'*' * name.endswith('*')}"
        steps = {e["step"]: e["data"] for e in read(kept[folder] / "events.jsonl")[0]} if folder in kept else {}
        found.append(Crash(label, kept.get(folder), trial, done.get(folder),
                           steps.get("boundary", {}).get("event_id"), "dispatch" in steps))
    return found


def listed(root, names=RUN):
    """Each order to crash that run.py gave, by the name of the round's own, and the runs that ended without a result.
    `names`: what a run can be called there. Nothing of a list with another name is used."""
    path = root / "orders.jsonl"
    lines = record.rows(path) if path.exists() else []
    strange = [line["run"] for line in lines if not isinstance(line["run"], str) or not names.fullmatch(line["run"])]
    if strange:
        raise ValueError(f"{path}: {strange[0]!r} is no name of a run")
    given, without = ([line for line in lines if ("no_result" in line) == ended] for ended in (False, True))
    orders, lost = {line["event_id"]: line for line in given}, {line["run"]: line for line in without}
    if len(orders) != len(given) or len(lost) != len(without):
        raise ValueError(f"{path}: one order is there twice")
    return orders, lost


def killed(said, order, began, ended):
    """What the kernel says of the server of this round and of its caller: that it ended one of them, and in that time. The
    second word of a line is the name of the computer, and that is left out."""
    began, ended = datetime.fromisoformat(began), datetime.fromisoformat(ended)
    return "".join(f"{at} {what}\n" for at, what, pid in KILLED.findall(said)
                   if int(pid) in (order.get("qemu_pid"), order.get("caller_pid"))
                   and began <= datetime.fromisoformat(at) <= ended)


def ended(path, run, said, began, folder):
    """A round without a result goes into the list. After an order to crash that needs what the kernel wrote."""
    if not RUN.fullmatch(run):
        raise ValueError(f"{run!r} is no name of a run")
    now, reason = datetime.now(timezone.utc).isoformat(), re.search(r"^(NOT STARTED|NOT A RESULT): .*$", said, re.M)
    orders = [line for line in (record.rows(path) if path.exists() else []) if line["run"] == run]
    lines = killed(said, orders[0], began, now) if len(orders) == 1 else ""
    if not reason or reason[1] == "NOT A RESULT" and orders and not lines:
        sys.exit(f"{run} stays in the number: the kernel does not say that it ended the server or the caller of this round")
    if lines:
        (folder / "kernel.txt").write_text(lines)
    with path.open("a") as f:
        f.write(json.dumps(dict(run=run, no_result=reason[1], why="lack of memory", began=began, ended=now)) + "\n")


def without_result(crash, order, lost):
    """Whether that line is about this crash. The lines of the kernel in its folder have to say it."""
    if order is None or order["run"] not in lost:
        return False
    line, meta, said = lost[order["run"]], crash.folder / "meta.json", crash.folder.parent / "kernel.txt"
    at = json.loads(meta.read_text())["provenance"]["date_utc"] if meta.exists() else order.get("at", "")
    if not (line["no_result"] == "NOT A RESULT" and line["began"] <= at <= line["ended"] and said.exists()
            and killed(said.read_text(), order, line["began"], line["ended"])):
        raise ValueError(f"{crash.folder}: the line that {order['run']} has no result does not fit this crash")
    return True


def of_ours(order):
    """Whether our build ran there, by what virtax said of itself before the crash."""
    return "+ayw." in order["virtax"]


def once(root, crashes):
    """A crash is known by the name that the round said on the server's console, whatever its folder is called."""
    seen = {}
    for name, event in crashes:
        if event in seen:
            raise ValueError(f"{root}: one crash is kept twice, as {seen[event]} and as {name}")
        seen[event] = name


def form(crash):
    """None where the files do not say it, because the round broke off."""
    path = crash.folder / "meta.json"
    return json.loads(path.read_text()).get("schema") if path.exists() else None


def ran(run, crash):
    """What this crash was made with. One that broke off does not say it, but the other rounds of its run do."""
    folders = [f for f in (crash.folder, *sorted(run.glob("*-*"))) if (f / "meta.json").exists()]
    if not folders:
        return None
    meta, = record.rows(folders[0] / "meta.json")
    made = meta["provenance"]
    # The rounds of form 4 were all made on virtual servers and do not say it.
    return meta.get("rig", "qemu"), meta["virtax"], made.get("build"), made["commit"]


def went_on(crash, said):
    """What speaks against it, although both judges say PASS. They do not look at these."""
    row, against = crash.row or {}, []
    if json.loads((crash.folder / "meta.json").read_text())["by_hand"] != []:
        against.append("helped_by_hand")
    if not (row.get("verdict") == "PASS" and row["hits"] == 1 and row["console_scan"] == "checked"
            and row.get("key_scan") == "checked" and record.fits(row, said)
            and observed(crash.folder, crash.trial)):
        against.append("run_py_did_not_count_it")
    return against


def again(root, checker):
    kept = [(run, crash) for name, run in runs(root) for crash in crashes(name, run)]
    if not kept:
        raise ValueError(f"no crash is kept in {root}")
    events = [crash.event for _, crash in kept if crash.event]
    once(root, [(crash.name, crash.event) for _, crash in kept if crash.event])
    orders, lost = listed(root)
    strange = [crash.name for _, crash in kept if crash.ordered and crash.event not in orders and (form(crash) or 0) > 5]
    if strange:
        raise ValueError(f"{root}/orders.jsonl does not have the order to crash of {', '.join(strange)}")
    command = f"python3 tests/rounds/again.py {root.as_posix()}"
    lines = [f"What both judges say of these crashes today: {command}", "",
             "round  judge.py    recheck.go  went on  confirmed  on the disk  silence_ms  longest wait after it_ms  reasons"]
    facts, series, writes, unknown, older, early, neither = [], {}, {}, [], [], [], []

    def fact(name, value, unit, n, commit):
        facts.append("FACT " + json.dumps(dict(id=f"{root.name}-{name}", value=value, unit=unit, n=n, worst=None,
                                               commit=commit, run=command)))

    def tell(name, *cells):
        lines.append(one_line((6, 11, 11, 8, 10, 12, 11, 25, 0), (name, *cells)))

    for run, crash in kept:
        name, plain = crash.name, crash.name.rstrip("*")
        if not crash.ordered:
            early.append(plain)
            tell(name, *[None] * 7, "stopped_before_the_order_to_crash" if crash.folder else "not_begun")
            continue
        silence = longest = None
        if (crash.folder / "meta.json").exists():
            python, other = record.ask(crash.folder, checker)
            if python != other:
                raise ValueError(f"the judges do not agree about {crash.folder}")
            words = python["verdict"], other["verdict"]
            numbers, reasons = (python["confirmed"], python["on_disk"]), list(python["reasons"])
            # Only when nothing else is wrong. A round of an older form that shows a failure is a failure.
            if reasons == [f"recorded_before_form_{OLDEST}"]:
                older.append(plain)
                tell(name, *words, None, *numbers, None, None, *reasons)
                continue
            against = went_on(crash, python) if python["verdict"] == "PASS" else []
            good, reasons = python["verdict"] == "PASS" and not against, reasons + against
        else:
            words, numbers, good, reasons = (None, None), (None, None), False, ["broke_off_after_the_order_to_crash"]
        if without_result(crash, orders.get(crash.event), lost):
            good, reasons = False, [*reasons, "no_result:lack_of_memory"]
            if not of_ours(orders[crash.event]):
                neither.append(plain)
                tell(name, *words, None, *numbers, None, None, " ".join(reasons))
                continue
        made = ran(run, crash)
        if made:
            series.setdefault(made, []).append(good)
            writes.setdefault(made, []).append(numbers[0] and record.before_the_crash(crash.folder, numbers[1]))
        else:
            unknown.append(plain)
        if good:
            silence = python["silence_ms"]
            later = waits(crash.folder, silence)
            longest = max(took for _, took in later) if later and later[-1][0] >= UNTIL else None
            fact(f"silence-{name}", silence, "ms without an answer", 1, made[-1])
            if longest is not None:
                fact(f"later-{name}", longest, "ms, the longest wait for work after the comeback", 1, made[-1])
            if python["new_connection_ms"] is not None:
                fact(f"new-{name}", python["new_connection_ms"], "ms from the order to crash to an answer on a new connection",
                     1, made[-1])
        tell(name, *words, "yes" if good else "no", *numbers, silence, longest, " ".join(reasons))
    for event, order in orders.items():
        if event not in events:
            series.setdefault((order["rig"], order["virtax"], order["build"], order["commit"]), []).append(False)
            tell(order["run"], None, None, "no", *[None] * 4, "its_files_are_not_here")
    for run, line in lost.items():
        if line["no_result"] == "NOT STARTED":
            tell(run, *[None] * 7, "not_started:lack_of_memory")
    if any(crash.name.endswith("*") for _, crash in kept):
        lines.append("* was set aside: results/superseded/README.md")
    for names, why in ((older, "Not counted, because the judges ask for more than their files have"),
                       (early, "Not counted, because no order to crash was given"),
                       (neither, "Neither for nor against, because the computer under the server had no memory left"),
                       (unknown, "Counts in each number as a machine that did not go on, because nothing says what it was "
                                 "made with")):
        if names:
            lines.append(f"{why}: {', '.join(names)}")
    lines.append("A run of before form 6 whose files were not put here is not seen by this." if orders else
                 "A run whose files were not put here is not seen by this.")
    for (rig, virtax, build, commit), goods in sorted(series.items(), key=str):
        goods += [False] * len(unknown)
        if sum((rig, build, commit) == (other[0], *other[2:]) for other in series) > 1:
            raise ValueError(f"{root}: two numbers have one name, because {commit} ran with two versions of virtax")
        fact(f"went-on-{rig}-{(build or 'plain')[:8]}-{commit[:8]}", sum(goods),
             f"crashes of {KINDS[rig]} after which the machine went on, as both judges say ({virtax.split(',')[0]})",
             len(goods), commit)
        disk = record.on_the_disk(writes.get((rig, virtax, build, commit), []))
        if disk["n"]:
            fact(f"confirmed-before-on-disk-{rig}-{(build or 'plain')[:8]}-{commit[:8]}", disk["value"], disk["unit"],
                 disk["n"], commit)
    return "\n".join([*lines, *([""] if facts else []), *facts]) + "\n"


def main(root, check):
    with tempfile.TemporaryDirectory() as d:
        text = again(root, record.build(Path(d) / "recheck"))
    target = root / "again.txt"
    if not check:
        target.write_text(text, encoding="utf-8", newline="\n")
    elif not target.is_file() or target.read_text(encoding="utf-8") != text:
        sys.exit(f"{target} differs from what the raw files say: python3 tests/rounds/again.py {root.as_posix()}")
    print(text, end="")


if __name__ == "__main__":
    if len(sys.argv) == 7 and sys.argv[1] == "--ended":
        sys.exit(ended(Path(sys.argv[2]), sys.argv[3], Path(sys.argv[4]).read_text(), sys.argv[5], Path(sys.argv[6])))
    if len(sys.argv) not in (2, 3) or sys.argv[2:] not in ([], ["--check"]):
        sys.exit(__doc__)
    main(Path(sys.argv[1]), bool(sys.argv[2:]))
