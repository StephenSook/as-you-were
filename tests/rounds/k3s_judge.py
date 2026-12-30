# SPDX-License-Identifier: Apache-2.0
"""Did Kubernetes see anything of the crash of the server under it? Read from what k3s.py wrote down, by the bars in k3s.json.

At the end both nodes and all pods have to be the same ones, Ready since the same moment, and no container was started
again. Each node has to have reported since the crash: else it would be Ready only because Kubernetes still waits for it. In
between no line of the two requests that stayed open may say otherwise, and both have to be open at the last look. The first look
after the crash has to begin after the clients had answers again. The open sessions of psql, redis-cli and curl are
judged beside it, by stock_judge.py.

k3s_judge.py results/k3s            writes the sessions and the answers of Kubernetes to again.txt
k3s_judge.py results/k3s --check    fails if those rounds say something else today
"""
from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys
import tarfile
import tempfile
from types import SimpleNamespace

BARS = json.loads(Path(__file__).with_name("k3s.json").read_text())
WAIT = BARS["seconds"] * 1_000_000_000
WATCHES = {"nodes": "watch-nodes.jsonl", "pods": "watch-pods.jsonl"}
PAPERS = "orders.txt", "README.md", "third-count.txt"  # They lie beside the rounds and decide nothing.
LOOKS = "before", "answered", "later"
QUESTIONS = [(when, what) for when in LOOKS for what in ("nodes", "pods", "events", "leases")]
LEASES = "kube-node-lease"  # The namespace in which Kubernetes keeps those of its nodes, each with the name of its node.
BAD = OSError, ValueError, KeyError, TypeError, AttributeError, IndexError, RecursionError, OverflowError


def need(ok):
    if not ok:
        raise ValueError


def unique(pairs):
    found = dict(pairs)
    need(len(found) == len(pairs))
    return found


def rows(path):
    need(not path.is_symlink())
    need(path.is_file())
    with path.open(encoding="utf-8") as f:
        for line in f:
            need(line.endswith("\n"))
            row = json.loads(line, object_pairs_hook=unique)
            need(isinstance(row, dict))
            yield row


def number(value):
    need(type(value) is int and value >= 0)
    return value


def word(value):
    need(isinstance(value, str) and value.strip())
    return value


def time_of(value):
    need(datetime.fromisoformat(word(value)).tzinfo is not None)
    return value


def asked(folder):
    """What Kubernetes answered, by the look and the question, and when each look began and ended."""
    lines = list(rows(folder / "kube.jsonl"))
    need([(r["when"], r["what"]) for r in lines] == QUESTIONS)
    end, looks, sent, back = 0, {}, {}, {}
    for (when, what), line in zip(QUESTIONS, lines):
        at, reply = number(line["sent_ns"]), number(line["t_ns"])
        need(end <= at <= reply)
        sent.setdefault(when, at)
        back[when] = end = reply
        if "ended" in line:
            continue
        need(isinstance(line["items"], list))
        looks[when, what] = objects(line["items"])
        if what in WATCHES:
            for item in line["items"]:
                word(item["metadata"]["name"])
                need(isinstance(item["status"], dict) and isinstance(item["spec"], dict))
    return looks, sent, back


def ready_since(item):
    conditions = item["status"]["conditions"]
    need(isinstance(conditions, list))
    condition, = [c for c in conditions if c["type"] == "Ready"]
    need(condition["status"] in ("True", "False", "Unknown"))
    since = time_of(condition["lastTransitionTime"])
    return since if condition["status"] == "True" else None


def deleting(item):
    stamp = item["metadata"].get("deletionTimestamp")
    return stamp is not None and bool(time_of(stamp))


def objects(items):
    return unique([(word(item["metadata"]["uid"]), item) for item in items])


def node(item):
    taints = item["spec"].get("taints", [])
    need(isinstance(taints, list))
    keys = set()
    for t in taints:
        need(isinstance(t.get("value", ""), str))
        keys.add((word(t["key"]), word(t.get("effect", "-")), t.get("value", "")))
    return word(item["status"]["nodeInfo"]["bootID"]), keys


def pod(item):
    containers = item["status"]["containerStatuses"]
    need(isinstance(containers, list) and containers)
    found = unique([(word(c["name"]), (word(c["containerID"]), number(c["restartCount"]),
                                       time_of(c["state"]["running"]["startedAt"]))) for c in containers])
    return word(item["spec"]["nodeName"]), found


def unchanged(what, was, now):
    since = ready_since(was)
    need(since is not None)
    before = node(was) if what == "nodes" else pod(was)
    if now is None or ready_since(now) != since or deleting(now):
        return False
    if what == "pods":
        return pod(now) == before
    boot, taints = node(now)
    return boot == before[0] and taints <= before[1]


def compare(looks, what):
    before, later = looks["before", what], looks["later", what]
    need(len(before) == 2 if what == "nodes" else bool(before))
    same = sum(unchanged(what, item, later.get(uid)) for uid, item in before.items())
    return f"{same}/{len(before)}", same == len(before) == len(later)


def lease(looks, when, name):
    found, = [item for item in looks[when, "leases"].values()
              if (item["metadata"]["namespace"], item["metadata"]["name"]) == (LEASES, name)]
    return ((word(found["metadata"]["uid"]), word(found["spec"]["holderIdentity"])),
            datetime.fromisoformat(time_of(found["spec"]["renewTime"])))


def reported(looks):
    """Did the same holder renew the lease of each node between the two looks after the crash? By the clock of the node alone."""
    names = [item["metadata"]["name"] for item in looks["before", "nodes"].values()]
    all_did = True
    for name in names:
        (before, _), (after, first), (later, last) = (lease(looks, when, name) for when in LOOKS)
        all_did &= before == after == later and first < last
    return all_did


def warnings(looks):
    """New ones. A Kubernetes that is still starting gives no answer to the look in the middle, and the last one has them all."""
    need({("before", "events"), ("later", "events")} <= looks.keys())
    found = []
    for when in LOOKS:
        events = looks.get((when, "events"), {})
        need(all(e["type"] in ("Normal", "Warning") for e in events.values()))
        found.append({uid for uid, e in events.items() if e["type"] == "Warning"})
    return len((found[1] | found[2]) - found[0])


def old_row(path):
    """Is the row there that Postgres had committed a minute before the clients began?"""
    answer, = rows(path)
    need(answer["table"] == "f" or answer["table"] == "t" and answer["rows"] in ("0", "1"))
    return answer["table"] == "t" and answer["rows"] == "1"


def meanwhile(path, before, start, end):
    """Was the watch open at the last look, and did it show another one, a deletion or a loss of Ready in that time?"""
    changed, broken, ended, last = False, False, False, 0
    for line in rows(path):
        at = number(line["t_ns"])
        need(last <= at and not ended and (not broken or "ended" in line))
        last = at
        if "ended" in line:
            need(type(line["ended"]) is int and "said" not in line and isinstance(line["why"], str))
            ended = True
        elif isinstance(line["said"], str):  # Where the connection broke off in the middle of a line.
            broken = True
        elif start <= at <= end:
            said = line["said"]
            need(said["type"] in ("ADDED", "MODIFIED", "DELETED"))
            item = said["object"]
            uid = word(item["metadata"]["uid"])
            if said["type"] == "DELETED" or deleting(item) or uid not in before or ready_since(item) is None:
                changed = True
    need(ended)
    return last > end, changed


def begun(ordered, sent, back):
    start = back["before"] if ordered is None else number(ordered)
    need(back["before"] <= start <= sent["answered"])
    return start


def comeback(folder, ordered):
    """When the clients of the same round had the answers for which they waited through the crash. A look that began before that can
    have been answered by the Linux that was about to end."""
    import stock_judge

    lines = list(rows(folder / "clients.jsonl"))
    return number(stock_judge.comeback(SimpleNamespace(ordered=lambda: number(ordered), lines=lines)))


def incomplete(reason):
    return dict(verdict="INCOMPLETE", reasons=[reason], nodes="-", pods="-", open={}, warnings=None, old=None)


def evidence(folder, ordered):
    """All that Kubernetes saw, side by side. When it saw nothing, the first thing that is missing."""
    out, seen, missing = incomplete("missing_answers"), [], []

    def ask(reason, question, *words):
        try:
            return question(*words)
        except BAD:
            missing.append(reason)

    answers = ask("missing_answers", asked, folder)
    if not answers:
        return out
    looks, sent, back = answers
    if len(looks) < len(QUESTIONS):
        missing.append("missing_answers")
    out["warnings"] = ask("missing_answers", warnings, looks)
    try:
        out["old"] = old_row(folder / "old.json")
    except BAD:
        out["old"] = None  # Told as no answer. It fails nothing.
    start = ask("missing_order", begun, ordered, sent, back)
    for what, name in WATCHES.items():
        found = ask("missing_" + what, compare, looks, what)
        if not found:
            continue
        out[what], same = found
        if not same:
            seen.append(what + "_changed")
        window = looks["before", what], start, back["later"]
        watched = start is not None and ask("missing_watch", meanwhile, folder / name, *window)
        if watched:
            out["open"][what], changed = watched
            if changed:
                seen.append(what[:-1] + "_in_watch")
            if not out["open"][what]:
                missing.append("watch_ended")
    if ask("missing_leases", reported, looks) is False:
        seen.append("node_silent")
    if ordered is not None and (again := ask("missing_comeback", comeback, folder, ordered)) and sent["answered"] <= again:
        missing.append("asked_before_the_comeback")
    if sent["later"] - back["answered"] < WAIT:
        missing.append("too_soon")
    if seen:
        return dict(out, verdict="FAIL", reasons=seen)
    if missing:
        return dict(out, reasons=missing[:1])
    return dict(out, verdict="PASS", reasons=["no_crash" if ordered is None else "kubernetes_saw_nothing"])


def report(folder, ordered=None, different=None):
    """`different` is the one of k3s.py: what it makes of the same answers today has to stand in said.json."""
    out = evidence(folder, ordered)
    try:
        said, = rows(folder / "said.json")
        still = said.pop("watch_still_open")
        need(still.keys() == WATCHES.keys() and all(type(v) is bool for v in still.values()))
        if different is None:
            need(set(said) == {"nodes", "pods", "new_events"})
            return out
        need(not (folder / "kube.jsonl").is_symlink())
        need((folder / "kube.jsonl").is_file())
        matches = json.dumps(said, sort_keys=True) == json.dumps(different(folder), sort_keys=True)
    except BAD:
        if out["verdict"] == "INCOMPLETE":
            return out
        return dict(out, verdict="INCOMPLETE", reasons=["missing_summary"])
    if not matches:
        raise ValueError(f"{folder}: said.json differs from what k3s.py says today")
    return out


def order_at(witness, event):
    steps = list(rows(witness / "events.jsonl"))
    dispatch, = [s["data"] for s in steps if s["step"] == "dispatch"]
    panic, = [s["data"] for s in steps if s["step"] == "panic"]
    need(dispatch["event_id"] == panic["event_id"] == event)
    return number(panic["asked_ns"])


def line(name, case, result, left_out=False):
    told = {True: "yes", False: "no", None: "-"}
    opened = "/".join(told[result["open"].get(w)] for w in WATCHES)
    warnings, why = result["warnings"], result["reasons"] + ["not_counted"] * left_out
    return (f"{name + ' ' + case:<15} {result['verdict']:<11} {result['nodes']:<6} {result['pods']:<6} "
            f"{opened:<15} {'-' if warnings is None else warnings!s:<9} {told[result['old']]:<8} {' '.join(why)}")


def counted(sessions, orders):
    """The orders that stock_judge.py has in its number: its table says yes or no of each. It leaves a round of virtax alone
    out in the two cases that stock.json names, and then that round is in no number here either."""
    said = {}
    for words in map(str.split, sessions.splitlines()):
        if words[1:2] == ["panic"] or words[1:2] == ["-"]:
            said[words[0]] = words[3 if words[1] == "panic" else 2]
    return {event for event, order in orders.items() if said[order["run"]] in ("yes", "no")}


def table(root, runs, orders, different, inside):
    """One line for each round, and how often Kubernetes saw nothing in those of `inside`."""
    command = f"python3 tests/rounds/k3s_judge.py {root.as_posix()}"
    text = [f"What Kubernetes said: {command}", "",
            "round           verdict     nodes  pods   open node/pod   warnings  old row  reasons"]
    passed = set()
    for name, run in runs.items():
        text.append(line(name, "live", report(run / "1-live-clients", different=different)))
        given = [key for key, order in orders.items() if order["run"] == name]
        try:
            event, = given
            at = order_at(run / "1-panic", event)
        except BAD:
            at = -1  # Nothing says when the order was given.
        result = report(run / "1-panic-clients", at, different)
        text.append(line(name, "panic", result, not inside.intersection(given)))
        if at >= 0 and result["verdict"] == "PASS":
            passed.add(event)
    for event, order in orders.items():
        if order["run"] not in runs:
            text.append(line(order["run"], "panic", incomplete("missing_answers"), event not in inside))
    for kind in ("ours", "plain"):
        given = {key: orders[key] for key in inside if orders[key]["run"].endswith("-" + kind)}
        if given:
            commit, = {word(order["commit"]) for order in given.values()}
            text.append("FACT " + json.dumps(dict(
                id=f"k3s-kubernetes-saw-nothing-{kind}", value=len(passed.intersection(given)), n=len(given),
                worst=None, commit=commit, run=command, unit="orders to crash after which Kubernetes saw no change")))
    return "\n".join(text) + "\n"


def again(root, checker, into):
    import k3s
    import stock_judge as stock

    checks, unpacked = stock.CHECKS, stock.unpacked
    rounds = SimpleNamespace(iterdir=lambda: [path for path in root.iterdir() if path.name not in PAPERS])
    try:
        stock.CHECKS = tuple(check for check in checks if check is not stock.started_again)
        stock.unpacked = lambda _, into: unpacked(rounds, into)
        sessions = stock.again(root, checker, into)
    finally:
        stock.CHECKS, stock.unpacked = checks, unpacked
    # Asked by itself, stock_judge.py would want a start of Postgres that these rounds do not have.
    sessions = sessions.replace("the rounds of stock.py say", "the sessions in the rounds of k3s.py say")
    sessions = sessions.replace("tests/rounds/stock_judge.py", "tests/rounds/k3s_judge.py")
    orders, _ = stock.listed(root, stock.RUN)
    runs = {}
    for path in sorted(root.iterdir()):
        name = path.name.removesuffix(".tar.xz")
        if stock.RUN.fullmatch(name):
            runs[name] = path if path.is_dir() else into / name / name
    return sessions + "\n" + table(root, runs, orders, k3s.different, counted(sessions, orders))


def main(root, check):
    import record

    with tempfile.TemporaryDirectory() as programs, tempfile.TemporaryDirectory() as rounds:
        text = again(root, record.build(Path(programs) / "recheck"), Path(rounds))
    target = root / "again.txt"
    need(not target.is_symlink())
    if not check:
        target.write_bytes(text.encode())
    elif not target.is_file() or target.read_bytes() != text.encode():
        sys.exit(f"{target} differs from what the rounds say: python3 tests/rounds/k3s_judge.py {root.as_posix()}")
    print(text, end="")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3) or sys.argv[2:] not in ([], ["--check"]):
        sys.exit(__doc__)
    try:
        main(Path(sys.argv[1]), bool(sys.argv[2:]))
    except (*BAD, tarfile.TarError, EOFError, subprocess.SubprocessError, ImportError) as error:
        sys.exit(f"Cannot judge this series: {error or type(error).__name__}")
