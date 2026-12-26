#!/usr/bin/env python3
"""Draw the first crash of each kind in orders.jsonl, as seen by Kubernetes and two open sessions."""
import argparse
from datetime import UTC, datetime
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import textwrap

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "rounds")]
import draw
from draw import CORAL, FROST, INK, SOFT, TEAL, box, need, text
import k3s_judge as judge
del sys.path[:2]


def first(orders, kind):
    found = [order for order in orders if order["run"].endswith("-" + kind)]
    need(found, f"orders.jsonl names no {kind} round")
    order = found[0]
    name = order["run"]
    need(re.fullmatch(r"[0-9]+-" + kind, name), f"bad round name {name}")
    need(sum(o["run"] == name for o in orders) == 1, f"two orders for {name}")
    need((order["case"], order["round"], order["rig"]) == ("panic", 1, "qemu"), f"{name} is no virtual server panic")
    version = re.fullmatch(r"vx ([0-9.]+)(?:\+ayw\.([0-9a-f]{12}))?, built from ([0-9a-f]{40})\.", order["virtax"])
    need(version and len(version[1]) <= 12, f"{name} has no clear version of virtax")
    build = order["build"]
    if kind == "ours":
        need(build == version[3] and version[2] == build[:12], f"{name} has another build")
    else:
        need(build is None and version[2] is None, f"{name} is not virtax alone")
    return order, version[1]


def utc(stamp):
    return datetime.fromisoformat(judge.time_of(stamp)).astimezone(UTC)


def looks(folder, at, ours):
    answers, sent, back = judge.asked(folder)
    if ours:
        need(judge.reported(answers), "a node did not renew its lease")
    judge.begun(at, sent, back)
    need(sent["later"] - back["answered"] >= judge.WAIT, "the last look at Kubernetes came too soon")
    for when, what in judge.QUESTIONS:
        need((when, what) in answers or not ours and when == "answered", f"no answer for {when} {what}")
    return answers


def pairs(answers, what, count):
    before, later = answers["before", what], answers["later", what]
    need(len(before) == count and before.keys() == later.keys(), f"another set of {what}")
    for uid, was in before.items():
        now = later[uid]
        name = judge.word(was["metadata"]["name"])
        need(now["metadata"]["name"] == name, f"{name} changed its name")
        need(all(judge.ready_since(i) and not judge.deleting(i) for i in (was, now)), f"{name} was not Ready")
        yield name, was, now


def nodes(answers, ours):
    boots = {}
    for name, was, now in pairs(answers, "nodes", 2):
        ids = [judge.node(item)[0] for item in (was, now)]
        need(all(re.fullmatch("[0-9a-f]{8}", boot[:8]) for boot in ids), f"{name} has a bad bootID")
        need((ids[0] == ids[1]) == ours, f"{name} bootID tells another story")
        boots[name] = [boot[:8] for boot in ids]
    need(set(boots) == {"one", "two"}, "expected nodes one and two")
    return boots


def pods(answers, ours, order):
    found, starts = {}, []
    for name, was, now in pairs(answers, "pods", 3):
        node, before = judge.pod(was)
        after_node, later = judge.pod(now)
        role, = before
        need(node == after_node and node in ("one", "two"), f"{name} changed nodes")
        need(list(later) == [role] and name.startswith(role + "-"), f"{name} has another container name")
        old, a, start = before[role]
        new, b, end = later[role]
        need((old == new) == ours, f"{name} containerID tells another story")
        need(a == 0 and b == int(not ours), f"{name} has {a} then {b} restarts")
        first, last = utc(start), utc(end)
        need(first < order and (first == last if ours else last > order), f"{name} has unexpected start times")
        starts.append(last)
        found[role] = a, b, first, last
    need(set(found) == {"postgres", "redis", "coredns"}, "expected Postgres, Redis and CoreDNS")
    return found, round((max(starts) - order).total_seconds())


def cluster(folder, at, ours, order):
    answers = looks(folder, at, ours)
    boots = nodes(answers, ours)
    containers, seconds = pods(answers, ours, order)
    for what in ("nodes", "pods"):
        need(judge.compare(answers, what)[1] == ours, f"the judge disagrees about {what}")
        if ours:
            middle = {("before", what): answers["before", what], ("later", what): answers["answered", what]}
            need(judge.compare(middle, what)[1], f"{what} changed at the first look after the crash")
    return boots, containers, seconds


def questions(rows, client, what):
    return [r for r in rows if (r["client"], r["what"]) == (client, what)]


def one(rows, client, what):
    found = questions(rows, client, what)
    need(len(found) == 1, f"{client} has {len(found)} answers for {what}")
    return found[0]


def session(rows, client, what, at, ours):
    before, after = questions(rows, client, "connection")
    need(before["when"] == "before" and after["when"] == "after" and before["t_ns"] < at < after["t_ns"],
         f"{client} connection checks do not span the order")
    socket, = before["found"]
    need(socket["state"] == 1 and all(judge.number(socket[k]) for k in ("socket", "port", "to_port")),
         f"{client} had no open socket")
    need(after["found"] == ([socket] if ours else []), f"{client} connection tells another story")
    replies = questions(rows, client, what)
    errors = [r for r in rows if r["client"] == client and "ended" in r]
    need(errors == ([] if ours else replies[-1:]), f"{client} did not end as expected")
    for reply in replies:
        need(judge.number(reply["sent_ns"]) <= judge.number(reply["t_ns"]), f"{client} replied before it was asked")
    ended = None
    if not ours:
        last = replies.pop()
        need(last["t_ns"] > at and "said" not in last, f"{client} did not break off after the order")
        ended = last["ended"]
        need(ended in ("TimeoutError", "ConnectionError"), f"{client} ended with {ended}")
    times = [r["t_ns"] for r in replies]
    need(times == sorted(times) and times[0] < at, f"{client} has no clear answer before the order")
    split = sum(t < at for t in times)
    if ours:
        need(split < len(times), f"{client} has no answer after the order")
    return replies, split, ended


def counter(rows, at, ours):
    replies, split, ended = session(rows, "redis-cli", "count", at, ours)
    for n, r in enumerate(replies, 1):
        need(r["asked"] == "INCR panic-count" and r["said"] == [str(n)], "Redis did not give the next number")
    for what in ("id", "name"):
        said = [r["said"] for r in questions(rows, "redis-cli", what)]
        need(said == [said[0]] * (1 + ours) and said[0][0], f"Redis client {what} changed")
    check = one(rows, "another redis-cli", "count")
    last = replies[-1]["said"][0]
    need(check["asked"] == "GET panic-count" and check["sent_ns"] > at and check["said"] == ([last] if ours else [""]),
         "the new client found another Redis count")
    how = "Timed out" if ended == "TimeoutError" else "Lost connection"
    end = "Same connection, no number missing" if ours else f"{how} after {last}. Counter gone."
    return "Redis counter", replies[split - 1]["said"][0], last if ours else "gone", end


def transaction(rows, at, ours):
    replies, _, ended = session(rows, "psql", "who", at, ours)
    begin, row = (one(rows, "psql", what) for what in ("begin", "row"))
    need(begin["asked"] == "BEGIN;" and row["asked"] == "INSERT INTO panic.writes VALUES (0);" and
         begin["said"] == ["BEGIN"] and row["said"] == ["INSERT 0 1"] and
         begin["t_ns"] < row["t_ns"] <= replies[0]["sent_ns"], "no open transaction before the order")
    identities = []
    for r in replies:
        head, rule, cells, count = r["said"]
        pid, tx, start, _ = (cell.strip() for cell in cells.split("|"))
        need("pg_current_xact_id" in head and not set(rule) - set("-+") and count == "(1 row)"
             and pid.isdecimal() and tx.isdecimal() and start, "bad psql answer")
        identities.append((pid, tx, start))
    need(len(set(identities)) == 1, "psql changed process or transaction")
    commits = questions(rows, "psql", "commit")
    if ours:
        commit, = commits
        after = questions(rows, "psql", "connection")[-1]
        need(replies[-1]["t_ns"] > after["t_ns"], "psql did not report its transaction after the socket check")
        need(commit["asked"] == "COMMIT;" and commit["said"] == ["COMMIT"] and commit["sent_ns"] > replies[-1]["t_ns"],
             "psql did not commit the open transaction")
        end = "Same session answered " + commit["said"][0]
    else:
        need(not commits and not any(r.get("said") == ["COMMIT"] for r in rows if r["client"] == "psql"),
             "psql committed with virtax alone")
        end = "Timed out. Transaction lost." if ended == "TimeoutError" else "Connection and transaction lost"
    return f"transaction {identities[0][1]}", "open", "committed" if ours else "gone", end


def recent(rows, at, ours):
    writes = questions(rows, "psql", "write")
    begin = one(rows, "psql", "begin")["sent_ns"]
    need(writes, "no recent Postgres writes")
    for n, r in enumerate(writes, 1):
        need(r["asked"] == f"INSERT INTO panic.writes VALUES ({n});" and r["said"] == ["INSERT 0 1"]
             and r["t_ns"] < begin, "a recent Postgres write was not confirmed before BEGIN")
    query = "SELECT to_regclass('panic.writes') IS NOT NULL"
    table, = [r for r in questions(rows, "another psql", "table") if r["asked"] == query]
    need(table["sent_ns"] > at and table["said"] == (["t"] if ours else ["f"]), "the new psql saw another table result")
    if ours:
        read = one(rows, "another psql", "writes")
        need(read["sent_ns"] > one(rows, "psql", "commit")["t_ns"], "the new psql read before COMMIT")
        values, = read["said"]
        need(list(map(int, values.split(",")))[:len(writes) + 1] == list(range(len(writes) + 1)),
             "the new psql did not find the committed rows")
    return "present" if ours else "gone"


def checked(where, question, *args):
    try:
        return question(*args)
    except judge.BAD as why:
        raise draw.Refused(f"{where}: missing or invalid record ({type(why).__name__} {why})") from why


def old_row(path):
    answer, = judge.rows(path)
    need(judge.number(answer["sent_ns"]) <= judge.number(answer["t_ns"]), "old.json has its times reversed")
    need(answer["table"] != "f" or answer["rows"] is None, "old.json has rows without a table")
    return judge.old_row(path)


def read_round(series, orders, kind):
    ours = kind == "ours"
    order, version = first(orders, kind)
    run = series / order["run"]
    folder, witness = run / "1-panic-clients", run / "1-panic"
    at = checked(witness / "events.jsonl", judge.order_at, witness, judge.word(order["event_id"]))
    trial, = checked(folder / "trial.json", list, judge.rows(folder / "trial.json"))
    need(all(trial[k] == order[k] for k in ("case", "round", "run", "seed")) and trial["takeover"] is ours,
         f"{run.name} does not match its order")
    panic, = [r["data"] for r in judge.rows(witness / "events.jsonl") if r["step"] == "panic"]
    need(panic["planted"] == "sysrq" and "Kernel panic" in panic["line"], f"{run.name} has no sysrq panic")
    when = utc(order["at"])
    boots, containers, seconds = checked(folder / "kube.jsonl", cluster, folder, at, ours, when)
    old = checked(folder / "old.json", old_row, folder / "old.json")
    rows = checked(folder / "clients.jsonl", list, judge.rows(folder / "clients.jsonl"))
    return dict(name=run.name, version=version, day=when.date(), build=order["build"], boots=boots, pods=containers,
                seconds=seconds, redis=counter(rows, at, ours), psql=transaction(rows, at, ours),
                old="present" if old else "gone", recent=recent(rows, at, ours))


def machine_rows(r):
    yield "Node      Boot ID before -> after", SOFT
    for name in ("one", "two"):
        a, b = r["boots"][name]
        yield f"{name:<10}{a} -> {b}", FROST
    yield "Pod       Restarts Start time (UTC)", SOFT
    for name in ("postgres", "redis", "coredns"):
        a, b, start, end = r["pods"][name]
        yield f"{name:<10}{a} -> {b}   {start:%H:%M:%S} -> {end:%H:%M:%S}", FROST


def client_rows(r):
    yield "At the crash order -> at the end", SOFT
    for label, a, b, end in (r["psql"], r["redis"]):
        yield f"{label:<17}{a} -> {b}", FROST
        yield end, None
    yield "Rows committed by Postgres", SOFT
    yield f"A minute before clients began  {r['old']}", FROST
    yield f"Seconds before the crash       {r['recent']}", FROST


def column(x, y, rows, colour):
    parts = []
    for words, ink in rows:
        wide = len(words) * 22 * draw.WIDE
        need(wide <= draw.NARROW - 2 * draw.SIDE - 33, f"a line is too long: {words}")
        if ink is None:
            parts.append(box(x - 7, y - 25, wide + 14, 34, colour))
        parts.append(text(x, y, words, "mono", fill=ink or INK, textLength=f"{wide:.1f}"))
        y += 39
    return parts, y


def heading(r):
    if r["build"]:
        return ("with As You Were", "The same containers kept running",
                "Neither node rebooted. Both clients kept their connections.")
    return (f"virtax v{r['version']} alone", "Kubernetes mended itself",
            f"Both nodes rebooted. The last container restarted about {r['seconds']} s after the crash order.")


def block(r, x, y, narrow):
    name, result, summary = heading(r)
    colour = TEAL if r["build"] else CORAL
    top, left = y - 38, x + 26
    parts = [text(left, y, name, "name")]
    if narrow:
        y += 48
        parts.append(text(left, y, result, "name", fill=f"{colour};font-size:38px"))
    else:
        parts.append(text(draw.W - x, y, result, "name", fill=colour, text_anchor="end"))
    for line in textwrap.wrap(summary, 36 if narrow else 96):
        y += 40
        parts.append(text(left, y, line, "note"))
    y += 55
    machines, bottom = column(left, y, machine_rows(r), colour)
    clients, end = column(left if narrow else 858, bottom + 18 if narrow else y, client_rows(r), colour)
    parts += [box(x, top, 6, end - 25 - top, colour), *machines, *clients]
    return parts, end


def describe(r):
    if r["build"]:
        result = "With As You Were both nodes and all containers kept running"
    else:
        result = (f"With {heading(r)[0]} both nodes rebooted and Kubernetes mended itself, "
                  f"restarting the last container about {r['seconds']} s after the order")
    boots = ", ".join(f"{n} {a} to {b}" for n, (a, b) in sorted(r["boots"].items()))
    pods = ", ".join(f"{n} {a} to {b} restarts, started {x:%H:%M:%S} to {y:%H:%M:%S}"
                     for n, (a, b, x, y) in sorted(r["pods"].items()))
    clients = ", ".join(f"{label} {a} to {b} ({end.rstrip('.').replace('. ', ', ')})"
                        for label, a, b, end in (r["psql"], r["redis"]))
    return (f"{result} (boot IDs {boots}, UTC starts {pods}), {clients}, "
            f"Postgres row from a minute before clients began {r['old']}, recent commits {r['recent']}.")


def picture(series, plain, ours, narrow):
    x, width = (draw.SIDE, draw.NARROW) if narrow else (draw.EDGE, draw.W)
    title = "A server crash under Kubernetes"
    sub = "K3s in two machines of a virtual server whose Linux crashed, once with each build."
    alt = f"{sub} {describe(plain)} {describe(ours)}"
    if narrow:
        parts = [text(x, 92, "A server crash", "head less"), text(x, 172, "under Kubernetes", "head less")]
        y = 190
    else:
        parts, y = [text(x, 122, title, "head")], 134
    for line in textwrap.wrap(sub, 40 if narrow else 90):
        y += 36
        parts.append(text(x, y, line, "lead", fill=SOFT))
    for r in (plain, ours):
        half, y = block(r, x, y + (78 if r is plain else 52), narrow)
        parts += half
    foot = ["Rows of the last seconds: by design a virtax flush waits for neither the worker's own disk nor the pool.",
            f"{series.parent.name}/{series.name}  {plain['name']} on {plain['day']}, {ours['name']} on {ours['day']}. "
            f"As You Were build {ours['build'][:12]}.",
            "From orders.jsonl, events.jsonl, kube.jsonl, clients.jsonl and old.json."]
    y += 26
    for sentence in foot:
        for line in textwrap.wrap(sentence, 48 if narrow else 110, break_on_hyphens=False):
            parts.append(text(x, y, line, "small", fill=SOFT))
            y += 32
    return draw.svg(INK, FROST, title, alt, parts, size=(width, y + 12))


def make(series, pngs):
    orders = checked(series / "orders.jsonl", list, judge.rows(series / "orders.jsonl"))
    plain, ours = (checked(kind, read_round, series, orders, kind) for kind in ("plain", "ours"))
    need(plain["version"] == ours["version"], "two different versions of virtax")
    wide, narrow = (picture(series, plain, ours, small) for small in (False, True))
    out = {"kubernetes.svg": wide.encode("ascii"), "kubernetes-narrow.svg": narrow.encode("ascii")}
    if pngs:
        with tempfile.TemporaryDirectory() as room:
            out["kubernetes.png"] = draw.png(wide, draw.browser(), Path(room).resolve())
    return out


def main(args=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("series", type=Path)
    p.add_argument("--into", type=Path, default=draw.ROOT / "docs/pictures")
    p.add_argument("--no-png", action="store_true")
    args = p.parse_args(args)
    try:
        out = make(args.series.resolve(), not args.no_png)
        args.into.mkdir(parents=True, exist_ok=True)
        for name, data in out.items():
            (args.into / name).write_bytes(data)
    except (draw.Refused, *judge.BAD, subprocess.SubprocessError) as why:
        print(f"no picture: {type(why).__name__}: {why or 'missing or invalid record'}")
        return 1
    print(f"{len(out)} files in {args.into}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
