"""Counts the recorded runs in which server 3 died of something else than a panic, from the files of each run alone.

  died_sum.py <folder>               reads every run in it and writes summary.txt there: what became of each machine, and the
                                     numbers that a text may name, as tests/facts.py wants them. A run is a packed folder that
                                     died.py wrote (<run>.tar.xz), or such a folder
  died_sum.py --check <folder>       ends with 1 if summary.txt says something else
  died_sum.py --pack <from> <to>     packs each run into the folder <to>, and writes summary.txt there

A list that was written before the runs began has to be there (orders.txt, see ordered.py). Each of its runs is shown, or the
list says why it is not. The test was repaired between some of them. So the numbers of one way to die are those of the runs
with the newest tests of that way, however they ended, and every other run is shown above them.

A run counts and is packed only when its files were searched for the keys of its servers and none is in them (key-scan.json, which
died.py writes). searched-before.txt names the runs that were played before that search was there.

How long nobody answered is counted from one good answer to the next one."""
from hashlib import sha256
import json
from pathlib import Path
import sys
import tarfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "qemu")]
import cluster_sum
from cluster_sum import name_of, plain, runs, spread, with_numbers
import died
from disks_judge import SCAN, searched
import ordered

SEC, HIT = 10**9, "worker-3"
MARK = "control.jsonl"  # Every run has it that came as far as machines.
BEFORE = HERE / "searched-before.txt"


def rows(path):
    return [json.loads(line) for line in path.read_text().splitlines()]


def owners(control, root):
    """Where each of the run's own machines is, and in which phase, by its number."""
    mine = {}
    for m in control["said"]["ctl-1"]["machine"]:
        run, _, number = (m["name"] or "").rpartition("-")
        if run and m["phase"] != "stopped":
            mine[int(number) - 1] = (run, m.get("on"), m["phase"])
    if len(mine) != died.MACHINES or len({run for run, _, _ in mine.values()}) != 1:
        raise ValueError(f"{root}: virtax does not name eight machines of one run")
    return mine


def machine(root, i, before, after, since):
    """What became of one machine, from what its caller wrote down. Its silence is counted from that time on."""
    looks = rows(root / f"{i}.jsonl")
    good = [look for look in looks if look["boot"]]
    if not good:
        raise ValueError(f"{root}: machine {i} never answered")
    ends = [look["at_ns"] + look["took_ms"] * 1_000_000 for look in good]
    starts = [good[0]["boot"]]
    for look in good:
        if look["boot"] != starts[-1]:
            starts.append(look["boot"])
    if len(set(starts)) != len(starts):
        raise ValueError(f"{root}: machine {i} answered from an earlier start again")
    old = json.loads((root / str(i) / "verdict.json").read_text())
    return dict(machine=i, on=before[1], then_on=after[1], phase=after[2], starts=len(starts),
                went_on=len(starts) == 1 and old["verdict"] == "PASS", old_connections=old["reason"],
                marker=looks[-1]["disk"] == good[0]["disk"], silent_s=max(b - a for a, b in zip(ends, ends[1:]) if b > since) / SEC,
                looks=len(looks), answered=len(good), boots=starts,
                gone_s=(looks[-1]["at_ns"] - ends[-1]) / SEC if looks[-1] is not good[-1] else None)


def known_as(root):
    """A run by what its control nodes said, each with its time: so no two have the same."""
    return sha256((root / MARK).read_bytes()).hexdigest()


def no_key(root):
    """Refuses a run that was not searched for the keys of its servers, or holds one, however it ended."""
    said, before = searched(root), {line.split()[0] for line in BEFORE.read_text().splitlines() if line[:1] != "#"}
    if said != "checked" and ((root / SCAN).exists() or known_as(root) not in before):
        raise ValueError(f"{root}: the search for keys of its servers says {said}. Keep this folder private")


def judge(root):
    """What the files of a run say, in the words of died.py. The times of the server are the test's own."""
    told, control = json.loads((root / "way.json").read_text()), rows(root / "control.jsonl")
    servers = {row["server"]: row for row in rows(root / "servers.jsonl")}
    before, after = (owners(row, root) for row in (control[0], control[-1]))
    since = told["asked_ns"] if told["way"] == "twice" else 0  # The second of its two crashes.
    machines = [machine(root, i, before[i], after[i], since) for i in range(died.MACHINES)]
    found = dict(told, machines=machines)
    if [{k: m[k] for k in ("machine", "on", "then_on", "phase", "starts", "went_on", "marker", "old_connections")} for m in machines] \
            != [{k: m[k] for k in ("machine", "on", "then_on", "phase", "starts", "went_on", "marker", "old_connections")}
                for m in told["machines"]]:
        raise ValueError(f"{root}: way.json says something else of a machine than its caller wrote down")
    if any(abs(m["silent_s"] - t["silent_s"]) > 1.5 for m, t in zip(machines, told["machines"])):
        raise ValueError(f"{root}: way.json names another time without an answer")
    if len(control) != 2 or sorted(servers) != [1, 2, 3] or any(row["second_linux"] != told["takeover"] for row in servers.values()):
        raise ValueError(f"{root}: a server is not the one that it is meant to be")
    if len({boot for m in machines for boot in m["boots"]}) != sum(m["starts"] for m in machines):
        raise ValueError(f"{root}: two machines have one start")
    if told["way"] in died.SAYS and (told["planted"], told["named"]) != died.of_the_fault(
            told["way"], (root / "last-words.txt").read_text()):
        raise ValueError(f"{root}: way.json says something else of the fault than the server's console")
    if "looks" in told and told["looks"] != died.looked(*((root / name).read_text() for name in ("next-words.txt", "raise-status.txt"))):
        raise ValueError(f"{root}: way.json says something else of what our second Linux saw than the server does")
    if told["way"] == "twice" and died.of_the_fault("interrupt", (root / "first-words.txt").read_text()) != (True, True):
        raise ValueError(f"{root}: the server's console does not show the first of the two crashes")
    return found


def once(found):
    """No start of a machine stands in two runs."""
    seen = {}
    for name, one in found.items():
        for boot in (boot for m in one["machines"] for boot in m["boots"]):
            if seen.setdefault(boot, name) != name:
                raise ValueError(f"run {name} is run {seen[boot]} once more, or a part of it")


def words(found):
    text = died.words(dict(found, machines=[dict(m, silent_s=round(m["silent_s"], 1)) for m in found["machines"]])).splitlines()
    for at, m in enumerate(found["machines"], 1):
        text[at] += f"; {m['answered']} of {m['looks']} questions answered"
        if m["gone_s"]:
            text[at] = text[at].replace("marker on its disk False", "the marker on its disk could not be looked for")
            text[at] += f", and none in the last {m['gone_s']:.0f} s"
    return "\n".join(text)


def numbers(name, found, commit):
    """The runs of one way, as facts. Those on the server that died, and those beside it."""
    mine, beside = ([m for f in found for m in f["machines"] if (m["on"] == HIT) == there] for there in (True, False))
    kept = [sum(m["went_on"] for m in f["machines"] if m["on"] == HIT) for f in found]
    lines = {"as-promised": (sum(died.as_promised(f) for f in found), "runs", len(found), None),
             "went-on": (sum(kept), "machines", len(mine), min(kept)),
             "marker-kept": (sum(m["marker"] for m in mine), "machines", len(mine), None),
             "beside-went-on": (sum(m["went_on"] for m in beside), "machines", len(beside), None)}
    for key, values in (("silent-s", [m["silent_s"] for m in mine]), ("beside-silent-s", [m["silent_s"] for m in beside]),
                        ("login-s", [f["login_s"] for f in found]), ("worker-s", [f["worker_s"] for f in found]),
                        ("alarm-s", [f.get("alarm_s") for f in found]),
                        ("reset-by-hand-s", [f.get("reset_by_hand_s") for f in found])):
        middle, worst, n = spread(values)
        if n:
            lines[key] = (round(middle, 1), "seconds", n, round(worst, 1))
    return ["FACT " + json.dumps(dict(id=f"{name}-{key}", value=value, unit=unit, n=n, worst=worst, commit=commit, run=name))
            for key, (value, unit, n, worst) in lines.items()]


def summary(folder):
    order = ordered.of_the_list(folder)
    if order is None:
        raise ValueError(f"{folder}: there is no list that was written before the runs")
    with runs(folder, MARK) as roots:
        for root in roots:
            no_key(root)
        done = [root for root in roots if "broke" not in order[root.name][1]]
        if odd := [root.name for root in roots if (root / "way.json").is_file() != (root in done)]:
            raise ValueError(f"{folder}: the list and the files do not agree on whether these broke off: {', '.join(odd)}")
        found = {root.name: judge(root) for root in done}
    once(found)
    lines = [f"{name_of(folder)}: {len(order)} runs in which server 3 died of something else than a panic", ""]
    newest = {}
    for name, (called, run) in sorted(order.items(), key=lambda one: one[1][1]["began"]):
        lines.append(f"run {name}, ordered as {called}, began at {run['began'].replace('T', ' ')} UTC, tests of commit {run['tests']}")
        if "broke" in run:
            lines += [f"It broke off: {run['broke']}. It is in no number below", ""]
            continue
        one = found[name]
        if (run["code"] == 0) != died.as_promised(one):
            raise ValueError(f"{folder}: {called} ended with {run['code']}, and its files say something else")
        lines += [words(one), ""]
        newest[one["way"]] = run["tests"]
    facts = []
    for way, tests in sorted(newest.items()):
        names = [name for name, one in found.items() if one["way"] == way and order[name][1]["tests"] == tests]
        lines.append(f"The numbers of {way} are those of {', '.join(names)}, with the newest tests of it")
        facts += numbers(f"{name_of(folder)}-{way}", [found[name] for name in names], tests)
    return with_numbers([*lines, ""], facts)


def pack(source, target):
    with runs(source, MARK) as found:
        for run in found:
            no_key(run)
        target.mkdir(parents=True, exist_ok=True)
        for run in found:
            with tarfile.open(target / (run.name + ".tar.xz"), "x:xz") as tar:
                tar.add(run, run.name, filter=plain)


if __name__ == "__main__":
    raise SystemExit(cluster_sum.main(sys.argv[1:], pack, summary, __doc__))
