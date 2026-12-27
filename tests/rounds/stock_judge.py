"""Did the sessions of psql, redis-cli and curl go on? Read from what stock.py wrote down, by the bars in stock.json.

stock_judge.py results/stock            writes again.txt there, with a FACT line for each number that a text may name
stock_judge.py results/stock --check    fails when that file differs from what the rounds say

The folder holds the runs of stock.py, named <n>-ours and <n>-plain, each as a folder or as <name>.tar.xz, and orders.jsonl,
in which each order to crash was written down before it was given. An order without its round counts as one that did not go
on. So does one of our build when that list says, with the words of the kernel, that the computer under the server had no
memory left (next.sh play). A round of virtax alone counts neither for nor against in two cases: when the list says that of
it, or when ours of the same pair got no order, because its machines did not fit the kept region. The runs can be somebody
else's: no name out of them becomes a path or a line of again.txt."""
import json
from pathlib import Path
import re
import sys
import tarfile
import tempfile
from types import SimpleNamespace

if __package__:
    from . import judge, record
    from .again import listed, of_ours, once, one_line, without_result
    from .run import observed
    from .witness import OPEN
else:
    import judge
    import record
    from again import listed, of_ours, once, one_line, without_result
    from run import observed
    from witness import OPEN

BARS = json.loads(Path(__file__).with_name("stock.json").read_text())
N, MET, TIMES = (BARS[bar]["value"] for bar in ("writes", "met_ms", "region"))
TOO_SMALL, UNREAD = "region_too_small", "region_unread"
SESSIONS = "psql", "redis-cli", "curl"
ALL_THE_TIME = {"psql": "who", "redis-cli": "count", "curl": "ping"}  # What each of them goes on asking through the crash.
CASES = "live", "panic"
# What Postgres writes when it finds a database that was not shut down, or a page or a file that is not whole.
# A client that came too early gets a line too, and that one says nothing about the disk.
RECOVERED = re.compile("(?!.*the database system is starting up).*(not properly shut down|interrupted|recovery|redo|invalid|corrupt|could not|PANIC|FATAL|ERROR)")
RUN = re.compile("[0-9]+-(ours|plain)")


class Wrong(Exception):
    """All that a check found wrong."""


class Missing(Exception):
    """A check cannot decide."""


def places(run, case):
    """Where one round of a run is: what the clients were told, and the files of the witness, named as run.py names them."""
    if case not in CASES:
        raise ValueError(f"{case!r} is no case of these rounds")
    return Path(run) / f"1-{case}-clients", Path(run) / f"1-{case}"


class Talk:
    """What the clients asked and were told, by client and kind of question."""

    def __init__(self, run, case):
        path, self.witness = self.path, _ = places(run, case)
        self.lines = record.rows(path / "clients.jsonl")
        self.trial, = record.rows(path / "trial.json")
        self.panic = case == "panic"
        if self.trial["case"] != case:
            raise ValueError("the trial of another case")

    def said(self, client, what):
        return [line["said"] for line in self.lines if (line["client"], line["what"]) == (client, what) and "said" in line]

    def one(self, client, what):
        said, = self.said(client, what)
        return said

    def ordered(self):
        """When the order to crash was given, by the same clock."""
        panic, = [e["data"] for e in record.rows(self.witness / "events.jsonl") if e["step"] == "panic"]
        return panic["asked_ns"]


def named(client):
    return client.replace("-", "_")


def numbers(said):
    text, = said
    return [] if text == "none" else [int(n) for n in text.split(",")]


def row(said):
    """The cells of the only line in a table of psql."""
    head, rule, cells, count = said
    if set(rule) - set("-+") or count != "(1 row)":
        raise Missing
    return [cell.strip() for cell in cells.split("|")]


def fail(*found):
    """Each is (is it wrong, its name)."""
    names = list(dict.fromkeys(name for wrong, name in found if wrong))
    if names:
        raise Wrong(*names)


def witness(t):
    trial = {k: v for k, v in t.trial.items() if k not in ("key_scan", "run")}
    said = judge.report(t.witness)
    if said["verdict"] not in ("PASS", "FAIL") or not observed(t.witness, trial):
        raise Missing("witness_incomplete")
    if t.trial["key_scan"] != "checked":
        raise Missing("unchecked_keys")
    fail((said["verdict"] == "FAIL", "witness_did_not_go_on"))


def sessions(t):
    ends = [(named(line["client"]), line["ended"]) for line in t.lines if "ended" in line and line["client"] in SESSIONS]
    fail(*[(True, f"{client}_{'got_no_answer' if how == 'TimeoutError' else 'ended'}") for client, how in ends])
    if any(line.get("ended") for line in t.lines if line["client"] != "vx") or not all(t.said(client, "id") for client in ("redis-cli", "curl")):
        raise Missing


def connections(t):
    found = {(line["client"], line["when"]): line["found"] for line in t.lines if line["what"] == "connection"}
    if len(found) != 2 * len(SESSIONS):
        raise Missing
    lost = []
    for client in SESSIONS:
        before, = found[client, "before"]
        if before["state"] != OPEN:
            raise Missing
        lost.append((found[client, "after"] != [before], named(client) + "_connection_lost"))
    told = [t.said(client, what) for client, what in (("redis-cli", "id"), ("redis-cli", "name"), ("curl", "id"))]
    fail(*lost, *[(len({tuple(said) for said in all_said}) > 1, "redis_sees_another_client") for all_said in told])
    if [len(all_said) for all_said in told] != [2, 2, 2]:
        raise Missing


def transaction(t):
    who = [row(said) for said in t.said("psql", "who")]
    fail(*[(len({cells[i] for cells in who}) > 1, name) for i, name in enumerate((
        "another_backend", "another_transaction", "postgres_started_again"))])
    times = [line["t_ns"] for line in t.lines if (line["client"], line["what"]) == ("psql", "who") and "said" in line]
    back = min(line["t_ns"] for line in t.lines if line["what"] == "connection" and line["when"] == "after")
    if len(who) < 3 or not times[0] < back < times[-1] or not all(cell.isdecimal() for cell in who[0][:2]):
        raise Missing


def commit(t):
    everything = list(range(N + 1))
    hidden, done, seen = t.one("another psql", "hidden"), t.one("psql", "commit"), t.one("another psql", "writes")
    fail((numbers(row(t.one("psql", "rows"))) != everything, "transaction_lost_rows"),
         (hidden != ["0"], "row_seen_before_commit"),
         (done != ["COMMIT"], "not_committed"),
         (0 not in numbers(seen), "row_not_there_after_commit"),
         (t.one("psql", "checkpoint") != ["CHECKPOINT"], "no_checkpoint"),
         (t.said("psql", "later") != [["BEGIN"], ["INSERT 0 1"], ["COMMIT"]] or N + 1 not in numbers(seen), "no_new_transaction"))


def writes(t):
    asked = [line for line in t.lines if line["what"] == "write"]
    confirmed = {client: [line["said"] for line in asked if line["client"] == client]
                 for client in ("psql", "redis-cli", "redis-benchmark", "pgbench")}
    if [len(said) for said in confirmed.values()] != [N, N, 1, 1]:
        raise Missing
    before = list(range(1, N + 1))
    tables = [t.said("another psql", "table"), t.said("another psql", "writes"), t.said("another psql", "bench")]
    here = tables[0] == [["t"], ["t"]] and [n for n in numbers(*tables[1]) if 1 <= n <= N] == before == numbers(*tables[2])
    counts = [int(n) for n, in t.said("redis-cli", "count")]
    (last,), (bench,) = t.one("another redis-cli", "count"), t.one("another redis-cli", "bench")
    server = t.said("another redis-cli", "server")
    fail((not here, "postgres_writes_lost"),
         (t.one("another redis-cli", "writes") != [str(n) for n in before] or int(bench or 0) != N
          or int(last or 0) < max(counts), "redis_writes_lost"),
         (int(last or 0) > max(counts), "redis_counted_twice"),
         (counts != list(range(1, len(counts) + 1)), "redis_counted_anew"),
         (server[0] != server[-1], "redis_started_again"))
    if len(server) != 2 or len(server[0]) != 2 or tables[0] != [["t"], ["t"]]:
        raise Missing


def started_again(t):
    if not (t.panic and t.trial["takeover"]):
        return
    fail((any("ended" in line for line in t.lines if line["client"] == "vx"), "postgres_did_not_start_again"))
    kept = {table: numbers(t.one("a later psql", table)) for table in ("writes", "bench")}
    said = (t.path / "postgres-again.log").read_text()
    if [t.said("vx", what) for what in ("stop", "start")] != [[["done"]], [["done"]]] or said.count("starting PostgreSQL") != 1:
        raise Missing
    fail(("database system was shut down at" not in said or any(map(RECOVERED.match, said.splitlines())),
          "postgres_had_to_recover"),
         (kept != dict(writes=list(range(N + 2)), bench=list(range(1, N + 1))), "rows_lost_by_a_clean_stop"))


def curl(t):
    asked = [(line["asked"].split()[1], line["said"]) for line in t.lines
             if (line["client"], line["what"]) == ("curl", "ping") and "said" in line]
    fail((any(said != [f"${len(word)}", word] for word, said in asked), "curl_got_a_wrong_answer"))
    if [word for word, _ in asked] != [str(n) for n in range(1, len(asked) + 1)] or not asked:
        raise Missing


def waits(t):
    """For how long each of the three waited at most for an answer that came after the order to crash, in ms."""
    since = t.ordered()
    took = {client: [line["t_ns"] - line["sent_ns"] for line in t.lines
                     if line["client"] == client and "said" in line and line["t_ns"] > since] for client in SESSIONS}
    return {client: max(all_took, default=0) // 1_000_000 for client, all_took in took.items()}


def comeback(t):
    """When each of the three had an answer again for which it had waited through the crash. The Linux that was told to crash still
    answers for some ms, and never that late. So whatever was asked after this moment had its answer from the second one."""
    since = t.ordered()
    return max([line["t_ns"] for line in t.lines if (line["client"], line["what"]) == asked and "said" in line
                and line["t_ns"] > since and line["t_ns"] - line["sent_ns"] > MET * 1_000_000][0] for asked in ALL_THE_TIME.items())


def met(t):
    if not t.panic:
        return
    if min(waits(t).values()) <= MET:
        raise Missing("no_question_met_the_crash")
    since = t.ordered()
    asked = [line.get("sent_ns", line["t_ns"]) for line in t.lines if ALL_THE_TIME.get(line["client"]) != line["what"]]
    if min(at for at in asked if at > since) <= comeback(t):
        raise Missing("asked_before_the_comeback")


CHECKS = witness, sessions, connections, transaction, commit, writes, curl, started_again, met


def region(run, trial):
    """TOO_SMALL when the machines could ask the kept region for more than it has, UNREAD when nothing says how much it has.
    None when they fit, and always for a round of virtax alone, whatever its files say: this rule can never take from it a
    crash after which its sessions went on."""
    if trial["case"] != "panic" or not trial["takeover"]:
        return None
    try:
        said, = record.rows(places(run, "panic")[0] / "region.json")
        if said["keeps"] and said["machines"]:
            return TOO_SMALL if TIMES * sum(said["machines"]) > said["pages"] else None
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return UNREAD


def report(run, case):
    """All that is wrong, side by side. With nothing wrong, the first thing that is missing."""
    waited = None
    try:
        trial, = record.rows(places(run, case)[0] / "trial.json")
        if trial["key_scan"] == "FOUND":  # Also when nothing else is there.
            return dict(verdict="INCOMPLETE", reasons=["holds_a_key"], waited_ms=None)
        if region(run, trial) == TOO_SMALL:
            return dict(verdict="INCOMPLETE", reasons=[TOO_SMALL], waited_ms=None)
        t = Talk(run, case)
        if judge.report(t.witness)["verdict"] == "INVALID":
            return dict(verdict="INVALID", reasons=["server_fault"], waited_ms=None)
    except (OSError, ValueError, KeyError):
        return dict(verdict="INCOMPLETE", reasons=["missing_sessions"], waited_ms=None)
    wrong, gap = [], None
    for check in CHECKS:
        try:
            check(t)
        except Wrong as e:
            wrong += [name for name in e.args if name not in wrong]
        except (Missing, KeyError, TypeError, ValueError, IndexError, AttributeError, OSError) as e:
            gap = gap or (str(e) if isinstance(e, Missing) and str(e) else "missing_" + check.__name__)
    if t.panic:
        try:
            waited = waits(t)
        except (KeyError, TypeError, ValueError, OSError):
            pass
    if wrong:
        # A crash that the witness could not see is none that our build failed.
        verdict = "INCOMPLETE" if gap in ("witness_incomplete", "unchecked_keys") else "FAIL"
        return dict(verdict=verdict, reasons=wrong + [gap] * (verdict == "INCOMPLETE"), waited_ms=None)
    if gap:
        return dict(verdict="INCOMPLETE", reasons=[gap], waited_ms=waited)
    return dict(verdict="PASS", reasons=["sessions_went_on" if t.panic else "no_crash"], waited_ms=waited)


def expected(trial, said):
    """Did this round end as it had to?"""
    bar, = [p for p in BARS["planted"] if p["case"] == trial["case"]
            and (trial["case"] == "live" or p.get("takeover", False) == trial["takeover"])]
    return said["verdict"] == bar["expected"] and (
        set(bar["all_of"]) <= set(said["reasons"]) if "all_of" in bar else said["reasons"] == [bar["reason"]])


def terminal(run, case):
    """The session of psql with its open transaction as text, from BEGIN to the answer to COMMIT."""
    path, witness = places(run, case)
    lines = record.rows(path / "clients.jsonl") if (path / "clients.jsonl").exists() else []
    ours = [line for line in lines if line["client"] == "psql" and "sent_ns" in line]
    begin = next((line["sent_ns"] for line in ours if line["what"] == "begin"), None)
    if begin is None:
        return "psql did not get to its transaction.\n"
    shown = []
    for line in ours:
        if line["sent_ns"] >= begin and line["what"] not in ("checkpoint", "later"):
            shown.append((line["sent_ns"], "postgres=# " + line["asked"]))
            shown += [(line["t_ns"], text) for text in line.get("said", [f"({line.get('ended')}: psql has ended)"])]
    if (witness / "events.jsonl").exists() and (witness / "meta.json").exists():
        start = record.rows(witness / "meta.json")[0]["start_ns"]
        for e in record.rows(witness / "events.jsonl"):
            if e["step"] == "panic":
                shown.append((e["data"]["asked_ns"], "---- the server is told to crash"))
                shown.append((start + e["data"]["seen_ms"] * 1_000_000, "---- its console: " + e["data"]["line"]))
    head = ("What psql was asked and what it printed, from clients.jsonl, in seconds since BEGIN. psql prints no prompt when "
            "a program talks to it,\nso `postgres=#` was put before each question here. A line with ---- is not from psql.\n\n")
    return head + "".join(f"{(at - begin) / 1e9:9.3f}  {text}\n" for at, text in sorted(shown, key=lambda s: s[0]))


def unpacked(root, into):
    """The folder of each run, by its name. An archive can be somebody else's: it gets a new folder that holds nothing else,
    and one with a member outside of its own run is not unpacked at all."""
    found = {}
    for path in sorted(root.iterdir()):
        name = path.name.removesuffix(".tar.xz")
        if path.name in ("orders.jsonl", "again.txt"):
            continue
        if not RUN.fullmatch(name) or path.is_dir() != (name == path.name):
            raise ValueError(f"{path} is no run of this series")
        if name in found:
            raise ValueError(f"{name} is there twice")
        if path.is_file():
            with tarfile.open(path) as tar:
                strange = [m.name for m in tar.getmembers() if m.name.split("/")[0] != name or ".." in m.name.split("/")]
                if strange:
                    raise ValueError(f"{path.name} holds {strange[0]!r}, which is not of the run {name}")
                own = into / name
                own.mkdir(parents=True)
                tar.extractall(own, filter="data")
            path = own / name
        found[name] = path
    return found


def again(root, checker, into):
    command = f"python3 tests/rounds/stock_judge.py {root.as_posix()}"
    text = [f"What the rounds of stock.py say today: {command}", "",
            "round           verdict     went on  psql_ms  redis-cli_ms  curl_ms  reasons"]
    kinds = {"ours": [], "plain": []}
    waited = {client: [] for client in SESSIONS}
    (orders, lost), series, rounds, neither = listed(root, RUN), {}, [], []

    def tell(name, *cells):
        text.append(one_line((15, 11, 8, 8, 13, 8, 0), (name, *cells)))

    def kind_of(order):
        kind = "ours" if of_ours(order) else "plain"
        if not order["run"].endswith(kind):
            raise ValueError(f"{order['run']} is not of the kind that its name says")
        return kind

    def count(order, good):
        kind = kind_of(order)
        series.setdefault(kind, set()).add((order["virtax"], order["build"], order["commit"]))
        kinds[kind].append(good)

    for name, run in unpacked(root, into).items():
        trials = json.loads((run / "cases.json").read_text())
        if [t["case"] for t in trials] not in (list(CASES), list(reversed(CASES))):
            raise ValueError(f"{name}: its plan is not one of stock.py")
        for trial in trials:
            events = places(run, trial["case"])[1] / "events.jsonl"
            steps = {e["step"]: e["data"] for e in judge.read(events)[0]}  # As far as it goes, if the round was killed.
            rounds.append((name, run, trial, steps.get("dispatch", {}).get("event_id")))
    if not rounds and not orders:
        raise ValueError(f"{root} has no round and no order to crash")
    once(root, [(name, event) for name, _, _, event in rounds if event])
    # Only a round of ours without an order takes its pair along. So no crash that ours had can leave the number this way.
    ordered = {order["run"] for order in orders.values()}
    refused = {name.split("-")[0] for name, run, trial, _ in rounds
               if name.endswith("-ours") and name not in ordered and region(run, trial) == TOO_SMALL}
    left = "pair_left_out:" + TOO_SMALL
    for name, run, trial, event in rounds:
        folder, seen = places(run, trial["case"])
        said = report(run, trial["case"]) if folder.exists() else dict(verdict=None, reasons=["not_begun"], waited_ms=None)
        if (folder / "verdict.json").exists():  # Not when the program itself was killed.
            if record.rows(folder / "verdict.json") != [said]:
                raise ValueError(f"{name}: the judge of today says {said}, and its verdict.json does not")
            told, = record.rows(folder / "trial.json")
            if told != dict(trial, run=name, key_scan=told["key_scan"]):
                raise ValueError(f"{name}: trial.json is of another run or another trial")
        if (seen / "meta.json").exists():
            python, other = record.ask(seen, checker)
            if python != other:
                raise ValueError(f"the two judges of the witness do not agree about {name}")
        good, took = None, said["waited_ms"] or dict.fromkeys(SESSIONS)
        why = said["reasons"] + [UNREAD] * (folder.exists() and region(run, trial) == UNREAD)
        if event:
            if event not in orders:
                raise ValueError(f"{root}/orders.jsonl does not have the order to crash of {name}")
            order, good = orders[event], said["verdict"] == "PASS"
            if [order[k] for k in ("run", "rig", "round", "case", "seed")] != [name, "qemu", 1, trial["case"], trial["seed"]]:
                raise ValueError(f"{root}/orders.jsonl has the crash of {name} as one of another run or another trial")
            if (kind_of(order) == "ours") != trial["takeover"]:
                raise ValueError(f"{name} is not of the kind that its name says")
            no_result = without_result(SimpleNamespace(folder=seen), order, lost)
            why += ["no_result:lack_of_memory"] * no_result
            if no_result and not of_ours(order) or name.split("-")[0] in refused:
                neither.append(event)
                tell(f"{name} {trial['case']}", said["verdict"], None, *took.values(), " ".join(why if no_result else [*why, left]))
                continue
            good = good and not no_result
            count(order, good)
            if good and trial["takeover"]:
                for client in SESSIONS:
                    waited[client].append(took[client])
        tell(f"{name} {trial['case']}", said["verdict"], None if good is None else "yes" if good else "no",
             *took.values(), " ".join(why))
    for event in orders.keys() - {event for *_, event in rounds}:
        name = orders[event]["run"]
        if name.split("-")[0] in refused:
            neither.append(event)
            tell(name, None, None, None, None, None, "its_files_are_not_here " + left)
            continue
        count(orders[event], False)
        tell(name, None, "no", None, None, None, "its_files_are_not_here")
    for name, line in lost.items():
        if line["no_result"] == "NOT STARTED":
            tell(name, None, None, None, None, None, "not_started:lack_of_memory")
    if sum(map(len, kinds.values())) + len(neither) != len(orders):
        raise ValueError(f"{root}: there are {len(orders)} orders to crash, and {kinds} was counted")
    if any(len(made) > 1 for made in series.values()):
        raise ValueError(f"rounds of two builds or of two trees of the tests are in one number: {series}")
    given = [order["run"] for order in orders.values()]
    text += ["", "The orders to crash were given in this order: " + ", ".join(given)]
    for kind, goods in kinds.items():
        if goods:
            (virtax, _, commit), = series[kind]
            text.append("FACT " + json.dumps(dict(
                id=f"{root.name}-went-on-{kind}", value=sum(goods), n=len(goods), worst=None, commit=commit, run=command,
                unit="crashes of a virtual server after which the open sessions of psql, redis-cli and curl went on "
                     f"({virtax.split(',')[0]})")))
    for client, all_took in waited.items():
        if all_took:
            text.append("FACT " + json.dumps(dict(
                id=f"{root.name}-wait-{named(client)}", value=max(all_took), n=len(all_took), worst=None, run=command,
                commit=next(iter(series["ours"]))[2], unit=f"ms that {client} waited at most for an answer in these crashes")))
    return "\n".join(text) + "\n"


def main(root, check):
    with tempfile.TemporaryDirectory() as programs, tempfile.TemporaryDirectory() as rounds:
        text = again(root, record.build(Path(programs) / "recheck"), Path(rounds))
    target = root / "again.txt"
    if not check:
        target.write_text(text, encoding="utf-8", newline="\n")
    elif not target.is_file() or target.read_text(encoding="utf-8") != text:
        sys.exit(f"{target} differs from what the rounds say: python3 tests/rounds/stock_judge.py {root.as_posix()}")
    print(text, end="")


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3) or sys.argv[2:] not in ([], ["--check"]):
        sys.exit(__doc__)
    main(Path(sys.argv[1]), bool(sys.argv[2:]))
