"""What a crash of three servers at once shows, from the files of cluster.py alone.

The round of each machine is judged as any other one (README.md), and here is what they have in common. PASS: all eight
machines went on, the crashes were one, every server that crashed came back in a second Linux, the control plane has a
leader and says what it said before, and every machine runs exactly once. If only one server crashes, the machines on the
others have to answer all the time. With spread.json the three crashes came one after the other, each at the time that is
written there. With new.jsonl one more machine was made after the crash, and it has to answer.

  cluster_judge.py <folder>...      judge.py and recheck.go read every round again, and have to agree"""
from collections import Counter
import json
from pathlib import Path
import re
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "qemu")]
from cluster_crash import SECOND, apart, bound
from judge import Round, read, report
from key_search import why_not
import record
from run import observed
from witness import Missing, Violation

WORKERS = {"worker-2": 2, "worker-3": 3}
FIELDS = ("node", "machine", "disk", "network", "port")
NODES = {"ingress-1", *WORKERS}
CONTROLS = {"ctl-1", "ctl-2", "ctl-3"}
QUIET = 30 * 10**9  # virtax gives up a silent server after this time.
PANIC = "Kernel panic - not syncing: sysrq"  # The end that cluster_crash.py plants.
MARK = "cases.json"  # Every run has it from its first moment on, with seeds that no other one has.


def no_key(root):
    """Refuses a run that was not searched for the keys of its servers, or holds one, however it ended."""
    if why := why_not(root, MARK):
        raise ValueError(f"{root}: {why}")


def together(said):
    """All three control nodes tell the same, name one leader, and every member serves."""
    if set(said) != CONTROLS:
        raise Missing("not_all_controls_asked")
    first = said["ctl-1"]
    return (first is not None and all(one == first for one in said.values()) and first["leader"] in said
            and {n["name"] for n in first["node"] if (n["health"], n["membership"]) == ("alive", "serving")} == NODES)


class Run:
    def __init__(self, root):
        self.root = root
        plan = json.loads((root / "cases.json").read_text())
        # The last one is of a machine that is made after the crash, if somebody asked for one.
        self.plan, self.more = [t for t in plan if t["round"] <= 16], [t for t in plan if t["round"] > 16]
        self.takeover = self.plan[0]["takeover"]
        self.servers, _ = read(root / "servers.jsonl")
        self.looks = read(root / "control.jsonl")[0]
        self.control = {row["when"]: row for row in self.looks}
        self.crashes = [row for row in read(root / "crash.jsonl")[0] if "server" in row]
        rows = read(root / "machines.jsonl")[0]
        self.ready = {row["id"]: row["ready_ns"] for row in rows}
        self.on = {row["id"]: row["on"] for row in rows}
        self.made_on = {row["id"]: row.get("made_on", row["on"]) for row in rows}
        self.from_point = {row["id"] for row in rows if row.get("from_point")}
        # The last look at each machine, as `vx machine get` showed it to a user.
        self.looked_up = {row["id"]: row for row in read(root / "looked-up.jsonl")[0]}
        self.dying = [s["server"] for s in self.servers if s.get("crash", True)]
        spread = root / "spread.json"
        self.spread = {int(n): after for n, after in json.loads(spread.read_text()).items()} if spread.exists() else None
        stays = root / "stays.json"
        self.stays = json.loads(stays.read_text())["stays"] if stays.exists() else None
        self.new = read(root / "new.jsonl")[0]
        # Each machine has a round before the crash. The one through it is another case, or for a machine beside the crash
        # a live one with a number above eight.
        before = [t for t in self.plan if t["case"] == "live" and t["round"] <= 8]
        self.live = [Round(root / f"{t['round']}-live") for t in before]
        self.then = [Round(root / f"{t['round']}-{t['case']}") for t in self.plan if t not in before]
        self.machines = {str(t["round"]): self.machine(t) for t in self.plan if t not in before}

    def vx_says(self, ident):
        row = self.looked_up.get(ident)
        if row is None:
            return None
        try:
            now = json.loads(row["json"])
            said = f"{now['phase']}, waiting for: {now.get('waiting') or 'nothing'}"
        except (TypeError, ValueError, KeyError):
            said = "no answer"
        return f"after {row['after_s']} s `vx machine get` says: {said}"

    def machine(self, trial):
        path = self.root / f"{trial['round']}-{trial['case']}"
        r, found = Round(path), report(path)
        before, panic, again = r.meta.get("before", {}), r.steps.get("panic", {}), None
        if "guest_restarted" in found["reasons"] and "inspection" in r.steps:
            again = r.stamps["inspection"] - panic["asked_ms"]
        ready, asked = self.ready.get(before.get("id")), panic.get("asked_ns")
        # A caller of a machine that goes on writes on. Only what was confirmed by then had to outlive the crash.
        crash = panic.get("seen_ms")
        early = None if crash is None else sum(answer["t_ms"] <= crash for answer in r.answers)
        # And what was confirmed before anybody had ordered a crash at all. A time of the caller has whole milliseconds, so
        # one in the same millisecond as the order can be from after it.
        order, start = min((int(row["asked_ns"]) for row in self.crashes), default=None), r.meta.get("start_ns")
        earlier = None if None in (crash, order, start) else sum(
            start + (answer["t_ms"] + 1) * 1_000_000 <= order for answer in r.answers)
        # What a machine beside the crash was asked on new connections meanwhile.
        beside, _ = read(path.with_suffix(".jsonl")) if trial["case"] == "live" else ([], None)
        return dict(id=before.get("id"), on=before.get("on"), made_on=self.made_on.get(before.get("id")),
                    from_point=before.get("id") in self.from_point, vx_says=self.vx_says(before.get("id")),
                    case=trial["case"], asked_ns=asked,
                    beside=beside, longest_wait_ms=max((row["took_ms"] for row in beside), default=None),
                    asked_beside=len(beside), answered_beside=sum(row["boot"] is not None for row in beside),
                    longest_pause_ms=longest_pause(beside),
                    pauses_ms=self.pauses(r) if self.spread and "start_ns" in r.meta else None,
                    boot=r.open.get("boot"),
                    age_s=round((asked - ready) / 1e9, 1) if ready and asked else None,
                    seen_ms=crash, start_ns=r.meta.get("start_ns"), **found, confirmed_before=early,
                    confirmed_before_order=earlier,
                    wrote_ms=None if crash is None or not r.answers else crash - r.answers[0]["t_ms"],
                    counts=observed(path, trial), again_ms=again,
                    disk_survived=marker_kept(r))


    def pauses(self, r):
        """How long this caller waited at each of the three crashes: the longest time without an answer that touches the time
        from the order to that crash until its server was back. Two crashes close to each other can have one and the same."""
        ends, found = [r.meta["start_ns"] + answer["t_ms"] * 1_000_000 for answer in r.answers], {}
        for row in self.crashes:
            asked, back = int(row["asked_ns"]), int(row["back_ns"])
            found[str(row["server"])] = max((round((b - a) / 1e6) for a, b in zip(ends, ends[1:]) if a < back and b > asked),
                                            default=None)
        return found


def marker_kept(r):
    """Has the machine's disk after the crash the marker that it had before it? As the two looks at it say, and not as
    the program says that wrote the files down. None: nobody looked."""
    looked = r.steps.get("inspection") or r.steps.get("close")
    return looked.get("disk") == r.open["disk"] if looked and "disk" in r.open else None


def longest_pause(looks):
    """The longest time in which this caller had no answer: from the end of one to the end of the next. An answer that
    never came makes it longer."""
    ends = [row["at_ns"] + row["took_ms"] * 1_000_000 for row in looks if row["boot"]]
    return max((round((b - a) / 1e6) for a, b in zip(ends, ends[1:])), default=None)


def rounds(c):
    """Eight machines, four on each worker. All of them were well just before, and each round tells of this one crash."""
    if any(report(r.path)["verdict"] != "PASS" for r in c.live):
        raise Missing("not_well_before")
    ids = {m["id"] for m in c.machines.values()}
    if Counter(m["on"] for m in c.machines.values()) != dict.fromkeys(WORKERS, 4) or len(ids) != 8:
        raise Missing("other_machines")
    if len(c.live) != 8 or {r.meta["before"]["id"] for r in c.live} != ids:
        raise Missing("not_well_before")
    crash = {row["server"]: (int(row["asked_ns"]), int(row["panic_seen_ns"])) for row in c.crashes}
    for m in c.machines.values():
        asked, seen = crash.get(WORKERS[m["on"]], (None, None))
        if (m["asked_ns"], m["seen_ms"]) != (asked, seen and (seen - m["start_ns"]) // 1_000_000):
            raise Missing("another_crash")
    if not all(m["counts"] for m in c.machines.values()):
        raise Missing("round_does_not_count")


def one_of_each(c):
    """No machine is shown as two. Each start of a machine has a boot ID and a secret of its own, each round a session and
    an event of its own. And the two rounds of one machine tell of the same start of it."""
    every = list({r.path: r for r in c.live + c.then}.values())
    names = [[r.open[name] for r in c.then] for name in ("boot", "ram_hash", "disk")]
    if any(len(set(of)) != len(of) for of in (*names, [r.open["session"] for r in every],
                                              [r.meta["event_id"] for r in every])):
        raise Violation("counted_twice")
    then = {r.meta["before"]["id"]: r.open for r in c.then}
    if any(r.open[name] != then[r.meta["before"]["id"]][name] for r in c.live for name in ("boot", "ram_hash", "disk")):
        raise Missing("another_start")


def one_story(c):
    """Each file tells of the same machines on the same workers and disks and of the same starts of the same servers,
    and the times follow each other as in a run. So no file can come from another run."""
    before, after = (c.control[when]["said"]["ctl-1"] for when in ("before", "after"))
    # A machine that a point was taken of is stopped by then. All others run.
    first, last = ({row["id"]: row for row in said["machine"] if row["phase"] != "stopped"} for said in (before, after))
    disks = {disk["id"] for disk in before["disk"]}
    crash = {row["server"]: row for row in c.crashes}
    of = {r.meta["before"]["id"]: r for r in c.live}
    if not set(first) == set(last) == set(c.on) == set(of) == {r.meta["before"]["id"] for r in c.then}:
        raise Missing("files_of_two_runs")
    asked, next_boot = min(int(row["asked_ns"]) for row in c.crashes), {}
    same = [len({row["boot_before"] for row in c.crashes}) == len(crash),
            read(c.root / "times.json")[0][0]["asked_ns"] == asked,
            c.control["after"]["at_ns"] > max(row["back_ns"] for row in c.crashes),
            all(uptime(crash[s["server"]]["panic"]) >= s["uptime_s"] for s in c.servers if s["server"] in crash)]
    for r in c.then:
        was, now, live = r.meta["before"], r.meta["after"], of[r.meta["before"]["id"]].meta
        i, n, boots = was["id"], WORKERS[was["on"]], [r.meta[f"server_boot_{when}"] for when in ("before", "after")]
        if now["phase"] != "running" or "on" not in now:
            raise Missing("last_place_unknown")
        mine = [d["disk"] for d in first[i]["shape"]["devices"] if d["kind"] == "block"]
        same += [was["on"] == c.on[i] == live["before"]["on"] == now["on"] == first[i]["on"] == last[i]["on"],
                 was["made"] == live["before"]["made"] == now["made"] == first[i]["made"] == last[i]["made"],
                 first[i]["phase"] == last[i]["phase"] == "running" and len(mine) == 1 and set(mine) <= disks,
                 live["server_boot_before"] == live["server_boot_after"] == boots[0],
                 next_boot.setdefault(n, boots[1]) == boots[1],
                 c.ready[i] < c.control["before"]["at_ns"] < live["start_ns"] < r.meta["start_ns"] < asked]
        if n in crash:
            seen = r.steps["kernel_changed"]
            same += [crash[n]["boot_before"] == boots[0] == seen["before"], seen["after"] == boots[1] != boots[0]]
        else:
            same.append(boots[0] == boots[1])
        disks -= set(mine)
    if not all(same):
        raise Missing("files_of_two_runs")


def others(c):
    """A machine whose server did not crash was asked from before the crash until virtax would have given up that server,
    and every answer came from the same start of it."""
    for m in c.machines.values():
        if m["case"] != "live":
            continue
        at = [row["at_ns"] for row in m["beside"]]
        start, end = (f(int(row[k]) for row in c.crashes) for f, k in ((min, "asked_ns"), (max, "panic_seen_ns")))
        if not at or at[0] > start or at[-1] < end + QUIET or max(b - a for a, b in zip(at, at[1:])) > 6 * 10**9:
            raise Missing("not_asked_all_the_time")
        if any(row["boot"] != m["boot"] for row in m["beside"]):
            raise Violation("the_others_noticed")


def one_crash(c):
    try:
        if c.spread is None:
            bound(c.crashes, c.dying)
        else:
            apart(c.crashes, c.spread)
    except ValueError as exc:
        raise Missing("not_one_crash" if c.spread is None else "not_the_planned_times") from exc


def new_machine(c):
    """One more machine was made on the planned worker after the last server was back, and its own round is a PASS."""
    if not c.new and not c.more:
        return
    if (len(c.new), len(c.more)) != (2, 1):
        raise Missing("new_machine_not_asked_for")
    (plan, row), (trial,), back = c.new, c.more, max(int(crash["back_ns"]) for crash in c.crashes)
    if plan != {"planned": row["on"]} or row["asked_ns"] <= back:
        raise Missing("another_new_machine")
    if row["error"] or not row["id"]:
        raise Violation("no_new_machine")
    r = Round(c.root / f"{trial['round']}-live")
    known = {one.open.get(name) for one in c.live + c.then for name in ("boot", "disk")}
    if (r.meta["trial"] != trial or trial["case"] != "live" or r.meta["start_ns"] <= row["ready_ns"] or row["id"] in c.on
            or (r.meta["before"]["id"], r.meta["before"]["on"]) != (row["id"], row["on"])
            or known & {r.open["boot"], r.open["disk"]}):
        raise Missing("another_new_machine")
    found = report(r.path)
    if found["verdict"] == "FAIL":
        raise Violation("new_machine_failed")
    if found["verdict"] != "PASS" or not observed(r.path, trial):
        raise Missing("new_machine_not_shown")


def every_server(c):
    """The plan says which servers crash: all three, or the one whose machines have a round through a crash, or server 1
    when no machine has one. When the plan says before the crash that server 1 stays up, which has no machine, it is the
    two workers with all eight. Those and no others did. Each was seen to panic, and seen again from outside as another
    Linux with virtax in it."""
    on = {WORKERS[m["on"]] for m in c.machines.values() if m["case"] != "live"}
    planned = [1, 2, 3] if len(on) == 2 else sorted(on) or [1]
    if c.stays is not None:
        planned = [2, 3] if c.stays == 1 and planned == [1, 2, 3] else []
    if c.dying != planned or [row["server"] for row in c.crashes] != planned:
        raise Missing("not_the_planned_servers")
    if any(row["planted"] != "sysrq" or PANIC not in row["panic"] for row in c.crashes):
        raise Missing("no_panic")
    seen = {row["server"]: row for row in read(c.root / "times.json")[0][0]["servers"]}
    for row in c.crashes:
        if any(ns is None for ns in (seen[row["server"]]["login_ns"], seen[row["server"]]["unit_ns"])):
            raise Violation("server_not_back")
        if min(seen[row["server"]]["login_ns"], seen[row["server"]]["unit_ns"]) <= int(row["panic_seen_ns"]):
            raise Missing("not_seen_to_come_back")


def comeback(c):
    if [s["server"] for s in c.servers] != [1, 2, 3]:
        raise Missing("missing_servers")
    ready = {s["server"]: s["second_linux"] for s in c.servers}
    if not c.crashes or any(row["back"] == SECOND and not ready[row["server"]] for row in c.crashes):
        raise Missing("unknown_second_linux")
    if c.takeover and any(row["back"] != SECOND for row in c.crashes):
        raise Violation("server_started_again")


def control_plane(c):
    before, after = (c.control[when]["said"] for when in ("before", "after"))
    if not together(before):
        raise Missing("control_plane_before")
    if c.control["after"]["at_ns"] < max(int(row["panic_seen_ns"]) for row in c.crashes) + QUIET:
        raise Missing("asked_too_early")
    if not together(after):
        raise Violation("control_plane_lost")
    if any(set(FIELDS) - set(said["ctl-1"]) for said in (before, after)):
        raise Missing("not_all_asked")
    # Any of the three may lead now. All else has to be as it was.
    if any(before["ctl-1"][kind] != after["ctl-1"][kind] for kind in FIELDS):
        raise Violation("control_plane_changed")


def once(c):
    """One process for each machine, on its own server, and never one more, whenever somebody looked. The machine's own
    count of starts is in its round."""
    if c.control["before"]["guests"] != dict.fromkeys(WORKERS, 4):
        raise Missing("other_guests")
    if any(n > 4 for look in c.looks for n in look["guests"].values()):
        raise Violation("started_twice")
    now = c.control["after"]["guests"]
    if set(now) != set(WORKERS):
        raise Missing("not_all_workers_asked")
    for n in now.values():
        if n != 4:
            raise Violation("started_twice" if n > 4 else "guest_gone")


def platform(c):
    if json.loads((c.root / "faults.json").read_text()) != dict.fromkeys("1234", 0):
        raise Missing("unchecked_server")


CHECKS = (rounds, one_of_each, one_story, others, one_crash, every_server, comeback, control_plane, once, platform,
          new_machine)


def judge(root, checks=CHECKS):
    c = Run(root)
    wrong, gaps = [], []
    for check in checks:
        try:
            check(c)
        except Violation as exc:
            wrong.append(str(exc))
        except Missing as exc:
            gaps.append(str(exc))
        except (KeyError, TypeError, ValueError, IndexError, AttributeError, OSError):
            gaps.append("missing_" + check.__name__)
    said = Counter(m["verdict"] for m in c.machines.values())
    of_machines = Counter(reason for m in c.machines.values() if m["verdict"] == "FAIL" for reason in m["reasons"])
    met = Counter(m["met_by"] for m in c.machines.values() if m["met_by"])
    faults, _ = read(root / "faults.json")
    if said["INVALID"] or faults and 3 in faults[0].values():
        verdict = "INVALID"
    elif wrong or said["FAIL"]:
        verdict = "FAIL"
    else:
        verdict = "INCOMPLETE" if gaps or said["INCOMPLETE"] or not c.machines else "PASS"
    return dict(verdict=verdict, reasons=wrong + [name for name, _ in of_machines.most_common()], gaps=gaps, of_run=wrong,
                takeover=c.takeover, kept=said["PASS"], of=len(c.machines), met=dict(met),
                machines={i: {k: v for k, v in m.items() if k not in ("beside", "boot")} for i, m in c.machines.items()},
                second_linux={str(s["server"]): s["second_linux"] for s in c.servers},
                back={str(row["server"]): row["back"] for row in c.crashes},
                up_s={str(row["server"]): uptime(row["panic"]) for row in c.crashes},
                gave_up=given_up(c), load=load(c),
                leader={when: (row["said"]["ctl-1"] or {}).get("leader") for when, row in c.control.items()},
                times=when(c), spread=c.spread, stays=c.stays, new=new_one(c))


def new_one(c):
    """How long the new machine took from the order until virtax said that it runs, in seconds, or what was said instead. And
    whether it answered as it has to."""
    if len(c.new) != 2:
        return None
    row, answered = c.new[1], True
    try:
        new_machine(c)
    except (Violation, Missing, KeyError, TypeError, ValueError, IndexError, AttributeError, OSError):
        answered = False
    return dict(on=row["on"], error=row["error"], answered=answered,
                ready_s=row["id"] and round((row["ready_ns"] - row["asked_ns"]) / 1e9, 1))


def uptime(line):
    """For how long that Linux ran when it wrote this line, by its own clock."""
    found = re.match(r"\[ *([0-9]+\.[0-9]+)\]", line)
    return found and round(float(found[1]), 1)


def given_up(c):
    """The members that virtax called dead at some time after the crash, and after how many seconds that was seen."""
    rows, _ = read(c.root / "times.json")
    if not rows or not c.crashes:
        return None
    found = {}
    for row in rows[0]["health"]:
        for name, health in row["said"].items():
            if health != "alive":
                found.setdefault(name, round((row["at_ns"] - rows[0]["asked_ns"]) / 1e9, 1))
    return found


def load(c):
    """Of the computer under the servers, in the last minute before the order to crash."""
    rows, _ = read(c.root / "times.json")
    return rows[0].get("load_before", [None])[0] if rows else None


def when(c):
    """Seconds from the order to crash until each part was seen again."""
    rows, _ = read(c.root / "times.json")
    if not rows or not c.crashes:
        return {}
    t, start = rows[0], rows[0]["asked_ns"]
    took = {"last panic": max(row["panic_seen_ns"] for row in c.crashes), "leader": t["leader_ns"]}
    for row in t["servers"]:
        took[f"server {row['server']} login"] = row["login_ns"]
        took[f"server {row['server']} virtax"] = row["unit_ns"]
    return {name: ns and round((ns - start) / 1e9, 2) for name, ns in took.items()}


LOST = ("original_connection_lost", "connection_silent")


def ready(found):
    """Which servers were ready for a crash. One that did not crash needs nothing."""
    return {n: second or n not in found["back"] for n, second in found["second_linux"].items()}


def whole(found):
    """Is nothing wrong with the run itself, whatever became of its machines? If something is, none of them counts as one
    that went on. That a server without a second Linux starts again is no fault of the run."""
    planned = {"server_started_again"} if found["takeover"] and not all(ready(found).values()) else set()
    return not found["gaps"] and set(found["of_run"]) == planned


def expected(found):
    """Did it come out as it has to? A machine goes on if a second Linux was ready on its server and on the one that all
    connections come in by. Any other one is lost, by name. This is about the plan and changes no verdict."""
    if not whole(found) or found["of"] != 8:
        return False
    for m in found["machines"].values():
        if not ready(found)[str(WORKERS[m["on"]])]:
            good = (m["verdict"], m["reasons"][0]) == ("FAIL", "guest_restarted")
        elif not ready(found)["1"]:
            good = m["verdict"] == "FAIL" and m["reasons"][0] in LOST
        else:
            good = m["verdict"] == "PASS"
        if not good:
            return False
    return True


def words(found):
    lines = []
    for i, m in found["machines"].items():
        if m["case"] == "live":
            lines.append(f"machine {i} on {m['on']}, whose server did not crash: {m['verdict']} {', '.join(m['reasons'])}; "
                         f"waited at most {m['longest_wait_ms']} ms for an answer. {m['answered_beside']} of "
                         f"{m['asked_beside']} questions were answered, at most {m['longest_pause_ms']} ms apart")
            continue
        # A comeback is over when the caller hears something again, and a new start when it finds the new one.
        time = m["silence_ms"] if m["verdict"] == "PASS" else m["again_ms"]
        moved = f", moved there from {m['made_on']}" if m["made_on"] not in (None, m["on"]) else ""
        moved += ", made from a point" if m["from_point"] else ""
        lines.append(f"machine {i} on {m['on']}{moved}, {m['age_s']} s old: {m['verdict']} {', '.join(m['reasons'])}; confirmed "
                     f"{m['confirmed']} ({m['confirmed_before_order']} before the order to crash, {m['confirmed_before']} until the panic was seen), on its disk {m['on_disk']}; "
                     f"marker {m['disk_survived']}; {'silent for' if m['verdict'] == 'PASS' else 'started again after'} "
                     f"{'?' if time is None else round(time / 1000, 1)} s")
        if m["verdict"] != "PASS" and m["vx_says"]:
            lines.append(f"  {m['vx_says']}")
        if m["pauses_ms"]:
            lines.append("  longest time without an answer at the crash of " + ", ".join(
                f"server {n}: {ms} ms" for n, ms in m["pauses_ms"].items()))
    if found["spread"]:
        lines.append("planned, in seconds after the first crash: " + ", ".join(
            f"server {n} {after:g}" for n, after in sorted(found["spread"].items(), key=lambda one: (one[1], one[0]))))
    if found["new"]:
        lines.append(f"one more machine on {found['new']['on']}: "
                     + (found["new"]["error"] or f"it ran {found['new']['ready_s']} s after the order")
                     + (", and it answered" if found["new"]["answered"] else ", and nothing shows that it answered"))
    if found.get("stays"):
        lines.append(f"planned: server {found['stays']} stays up, and the other two crash at once")
    lines += [f"server {n}: crashed after {found['up_s'][n]} s, came back by {how}" for n, how in found["back"].items()]
    lines.append(", ".join(f"{name} {s} s" for name, s in found["times"].items()))
    lines.append(f"the crash met {found['met'].get('request', 0)} requests and {found['met'].get('guest_line', 0)} lines of a guest")
    if found["gave_up"] is not None:
        lines.append("virtax called " + (", ".join(f"{name} dead after {s} s" for name, s in found["gave_up"].items())
                                         or "no server dead"))
    lines.append(f"leader: {found['leader'].get('before')} before, {found['leader'].get('after')} after")
    lines.append(f"{found['verdict']}: {found['kept']} of {found['of']} machines went on"
                 + "".join(f"; {name}" for name in found["reasons"])
                 + (f"; not shown: {', '.join(found['gaps'])}" if found["gaps"] else ""))
    return "\n".join(lines)


def trials(root):
    """Every planned round of a run, but for that of a machine that was to be made after the crash and never was."""
    made = any(row.get("id") for row in read(root / "new.jsonl")[0])
    return [t for t in json.loads((root / "cases.json").read_text()) if made or t["round"] <= 16]


def main(folders):
    good = bool(folders)
    with tempfile.TemporaryDirectory() as d:
        checker = record.build(Path(d) / "recheck")
        for n, root in enumerate(map(Path, folders)):
            try:
                no_key(root)
            except ValueError as exc:
                good = False
                print(exc, flush=True)
                continue
            found = judge(root)
            print(f"{root}\n{words(found)}")
            for trial in trials(root):
                name = f"{trial['round']}-{trial['case']}"
                try:
                    record.pack(root / name, Path(d) / f"run-{n}-{name}", checker)
                except (ValueError, OSError) as exc:
                    good = False
                    print(f"{name}: the two judges do not agree or cannot read it: {exc}")
            as_planned = expected(found)
            print("as planned" if as_planned else "NOT as planned", flush=True)
            good &= as_planned
    return 0 if good else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
