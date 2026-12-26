"""Count what the observer recorded. Run with Python 3.12 and round folders.

CALM           Explicit null order. No crash was requested.
LOST           Baseline, failed probes through the last batch, no return seen.
STARTED AGAIN  The API answered again with two changed Linux boot IDs.
WENT ON        Positive continuity of both nodes, all workloads, leases where
               required, sessions, work, data and watches. No incomplete input.
NOT KNOWN      Missing order, mixed evidence or any remaining gap in that proof.

See RULES.md for the decision order and limits. Names identify objects within
a recording. No folder, host name or database prefix selects a verdict.
"""

import argparse
import json
import re
from collections import defaultdict
from datetime import datetime
from itertools import groupby, pairwise
from pathlib import Path

MS = 1_000_000
PHASES = ("before", "answered", "later")
KINDS = ("nodes", "pods", "events")
STREAMS = {"psql": "who", "redis-cli": "count", "curl": "ping"}


def chain(values):
    """Only collapse adjacent equal values. A step back must remain visible."""
    return " -> ".join(str(x) if x is not None else "?" for x, _ in groupby(values)) or "?"


def ids(values):
    # Compare full IDs. Extend the display if two IDs share a prefix.
    values = [v.split("://")[-1] if v else None for v in values]
    width = 12
    while len({v[:width] for v in values if v}) < len(set(filter(None, values))):
        width += 4
    return chain(v and v[:width] for v in values)


def steady(values):
    return bool(values) and all(v is not None and v == values[0] for v in values)


def select(rows, what):
    return [r for r in rows if r["what"] == what]


def reply(row):
    return row.get("said", [None])[0] if row.get("said") else None


def answers(rows, what):
    return [reply(r) for r in select(rows, what)]


def number(value):
    return int(value) if re.fullmatch(r"[0-9]+", str(value)) else None


def numbers(values):
    if values is None:
        return "unknown"
    return ",".join(map(str, values)) or "none"


def row_list(rows, what):
    for r in reversed(select(rows, what)):
        for s in r.get("said", []):
            if s.strip() == "none":
                return []
            if re.fullmatch(r"\s*\d+(,\d+)*\s*", s):
                return [int(n) for n in s.split(",")]
    return None


def inserts(rows, what):
    result = []
    for r in select(rows, what):
        m = re.search(r"\bVALUES\s*\(\s*(\d+)\s*\)", r["asked"], re.I)
        if m and reply(r) == "INSERT 0 1":
            result.append(int(m[1]))
    return result


def valid_time(t):
    return type(t) is int and t >= 0


def check_row(row, stream):
    """Validate the envelope before using a row as a reply or a failure."""
    if not isinstance(row, dict) or not valid_time(row.get("t_ns")):
        return False
    if stream.startswith("watch-"):
        if "ended" in row:
            return "said" not in row and isinstance(row.get("why"), str)
        msg = row.get("said")
        return isinstance(msg, dict) and isinstance(msg.get("object"), dict) and "type" in msg
    what = row.get("what")
    if stream == "clients" and what == "connection":
        return (isinstance(row.get("found"), list) and row.get("when") in ("before", "after")
                and isinstance(row.get("client"), str))
    if not valid_time(row.get("sent_ns")) or row["sent_ns"] > row["t_ns"]:
        return False
    if stream == "kube":
        return (row.get("when") in PHASES and what in (*KINDS, "leases")
                and (("ended" in row and "items" not in row and bool(row["ended"]))
                     or ("ended" not in row and isinstance(row.get("items"), list)
                         and all(isinstance(i, dict) for i in row["items"]))))
    if not isinstance(row.get("client"), str) or not isinstance(what, str) or "asked" not in row:
        return False
    if "ended" in row:
        return "said" not in row and bool(row["ended"])
    if row["client"] == "curl" and what == "download":
        return isinstance(row.get("said"), (dict, list))
    return (isinstance(row["asked"], str) and isinstance(row.get("said"), list)
            and all(isinstance(s, str) for s in row["said"]))


class Round:
    def __init__(self, path):
        self.path = Path(path)
        self.out = [f"Round {self.path.name}"]
        self.defects = []
        self.reasons = []
        self.panic = None
        self.restarted = False
        self.lost = False
        order = self.document("order.json")
        self.asked = order.get("asked_ns")
        self.calm = "asked_ns" in order and self.asked is None
        if not valid_time(self.asked) and not self.calm:
            self.defects.append("missing or invalid asked_ns")
            self.asked = None
        anchor = str(self.asked) if self.asked is not None else "unknown"
        self.say("asked_ns=" + ("null (no order, no order gap)" if self.calm else anchor))
        self.kube = self.stream("kube")
        self.clients = self.stream("clients")
        self.watches = {k: self.stream("watch-" + k) for k in ("nodes", "pods")}
        self.legacy = (not select(self.kube, "leases")
                       and not (self.path / "settings.json").exists()
                       and not (self.path / "old.json").exists())
        self.copies = defaultdict(list)
        self.mem_only = False

    def say(self, line):
        self.out.append("  " + line)

    def need(self, condition, why):
        if not condition and why not in self.reasons:
            self.reasons.append(why)

    def text(self, filename):
        try:
            data = (self.path / filename).read_text(encoding="utf-8")
        except (OSError, UnicodeError):
            self.defects.append(filename + " missing or unreadable")
            return ""
        if not data.strip():
            self.defects.append(filename + " empty")
        elif not filename.endswith(".json") and not data.endswith("\n"):
            self.defects.append(filename + " unfinished last line")
        return data

    def document(self, filename):
        data = self.text(filename)
        if data:
            try:
                obj = json.loads(data)
                if isinstance(obj, dict):
                    return obj
            except ValueError:
                pass
            self.defects.append(filename + " invalid JSON object")
        return {}

    def stream(self, name):
        rows = []
        for i, line in enumerate(self.text(name + ".jsonl").splitlines(), 1):
            try:
                row = json.loads(line)
                if check_row(row, name):
                    if rows and row["t_ns"] < rows[-1]["t_ns"]:
                        self.defects.append(f"{name} line {i} out of time order")
                    rows.append(row)
                    continue
            except ValueError:
                pass
            self.defects.append(f"{name}.jsonl line {i} invalid or cut off")
        return sorted(rows, key=lambda r: r["t_ns"])

    def client(self, name):
        return [r for r in self.clients if r["client"] == name]

    def offset(self, t):
        if self.asked is None:
            return f"{t} ns"
        return f"{(t - self.asked) / MS:+.3f} ms"

    def spans(self, rows):
        if self.asked is None:
            return len(rows) >= 2
        boundary = self.panic + MS // 2 if self.panic else self.asked
        return (any(r["t_ns"] < self.asked for r in rows)
                and any(r.get("sent_ns", r["t_ns"]) > boundary for r in rows))

    def transcript(self):
        raw = self.text("psql.txt")
        rows = [r for r in self.client("psql")
                if r["what"] in ("begin", "row", "who", "rows", "commit")]
        if not raw or not rows or rows[0]["what"] != "begin":
            self.defects.append("cannot align psql.txt with BEGIN")
            return
        start = rows[0]["sent_ns"]
        expected = []
        for r in rows:
            expected.append((r["sent_ns"], "postgres=# " + r["asked"]))
            for s in r.get("said", []):
                expected.append((r["t_ns"], s))
        seen = []
        marks = []
        for sec, body in re.findall(r"^ *(\d+\.\d+)  (.*)$", raw, re.M):
            t = start + round(float(sec) * 1e9)
            if body.startswith("---- "):
                if "Kernel panic" in body:
                    marks.append(t)
                if "told to crash" in body and (self.asked is None or abs(t-self.asked) > MS):
                    self.defects.append("transcript order differs from order.json")
            elif not body.startswith("(") or body == "(1 row)":
                seen.append((t, body.strip()))
        match = len(seen) == len(expected) and all(
            abs(t - u) <= MS // 2 and a == b.strip()
            for (t, a), (u, b) in zip(seen, expected))
        if not match:
            self.defects.append("psql.txt conflicts with the timed session")
        if match and len(marks) == 1:
            self.panic = marks[0]
        if marks and (self.calm or len(marks) != 1):
            self.defects.append("conflicting console marks")
        note = ("console panic about " + self.offset(self.panic)
                if self.panic else f"panic marks {len(marks)}")
        self.say(f"psql.txt has seconds from BEGIN, added prompts and notes. "
                 f"{len(seen)} timed lines, match={match}, {note}.")

    def logs(self):
        for name in ("one.log", "two.log"):
            raw = self.text(name)
            starts = re.findall(r'time="([^"]+)" .*?msg="Starting k3s (agent )?v[\d.]', raw)
            up = raw.lower().count("k3s is up and running")
            waiting = len(re.findall(r"runtime core not ready|server is not ready", raw, re.I))
            roles = ", ".join(("agent" if role else "server") + " " + t for t, role in starts)
            self.say(f"{name} K3s starts {len(starts)} ({roles or 'time unknown'}), "
                     f"up messages {up}, startup waits {waiting} (guest clock).")
            if len(starts) > 1 or re.search(r"\bNodeNotReady\b", raw):
                self.need(False, name + " shows repeated starts or NodeNotReady")

    def interval(self, times, pivot, uncertain=False):
        left = [t for t in times if t < pivot]
        right = [t for t in times if t > pivot]
        if uncertain and any(abs(t-pivot) <= MS // 2 for t in times):
            return "ambiguous within rounding"
        if not left or not right:
            return "no earlier reply" if not left else "no later reply"
        a, b = max(left), min(right)
        return f"{(b-a)/MS:.3f} ms ({self.offset(a)} to {self.offset(b)})"

    def timing(self, label, rows, probe=None):
        times = [r["t_ns"] for r in rows if "said" in r or "items" in r]
        parts = []
        if self.asked is not None:
            parts.append("order gap " + self.interval(times, self.asked))
            if self.panic is not None and probe:
                parts.append("panic gap " + self.interval(times, self.panic, True))
        if probe:
            p = [r["t_ns"] for r in select(rows, probe) if "said" in r]
            if len(p) > 1:
                parts.append(f"max {probe} gap {max(b-a for a, b in pairwise(p))/MS:.3f} ms")
        for r in rows:
            if "ended" in r:
                t = r["t_ns"]
                prev = max((x for x in times if x < t), default=None)
                silence = f", {(t-prev)/MS:.3f} ms since reply" if prev is not None else ""
                parts.append(f"{r['ended']} at {self.offset(t)}{silence}")
        if parts:
            self.say(label + " | " + " | ".join(parts))

    def api(self):
        kinds = KINDS if self.legacy else (*KINDS, "leases")
        for phase in PHASES:
            rows = [r for r in self.kube if r["when"] == phase]
            if not set(kinds).issubset(r["what"] for r in rows):
                self.defects.append("incomplete kube questions " + phase)
            self.say(phase + " " + ", ".join(
                r["what"] + "=" + (str(len(r["items"])) if "items" in r else str(r["ended"]))
                for r in rows))
            if self.asked is not None and any(
                    r["t_ns"] >= self.asked if phase == "before" else r["sent_ns"] <= self.asked
                    for r in rows):
                self.defects.append("kube phase conflicts with order")
        self.timing("Kubernetes queries", [r for r in self.kube if "items" in r])
        if self.asked is not None:
            good = [r for r in self.kube if "items" in r]
            messages = good + [r for w in self.watches.values() for r in w if "said" in r]
            self.say("Kubernetes including watches | order gap " +
                     self.interval([r["t_ns"] for r in messages], self.asked))
            later = [r for r in self.kube if r["sent_ns"] > self.asked]
            failed = [r for r in later if "ended" in r]
            if later:
                self.say(f"First post-order query sent {self.offset(later[0]['sent_ns'])}. "
                         "Reply gaps include time without requests.")
            if failed:
                self.say(f"Failed queries {len(failed)} from {self.offset(failed[0]['t_ns'])}"
                         f" to {self.offset(failed[-1]['t_ns'])}.")
            self.lost = (any(r["what"] == "nodes" and r["items"] and r["t_ns"] < self.asked
                             for r in good)
                         and all(any(r["when"] == phase and r["what"] == "nodes" for r in failed)
                                 for phase in PHASES[1:])
                         and len(failed) == len(later)
                         and not any("kube" in s for s in self.defects))
        self.need(all("items" in r for r in self.kube), "failed Kubernetes queries")
        if not self.legacy:
            settings = self.document("settings.json")
            lifecycle = (settings.get("controller", {}).get("kubecontrollermanager.config.k8s.io", {})
                         .get("NodeLifecycleController", {}))
            grace = lifecycle.get("NodeMonitorGracePeriod")
            period = lifecycle.get("NodeMonitorPeriod")
            self.need(grace and period, "missing node timing settings")
            self.say(f"NodeMonitorGracePeriod {grace}, check period {period}. "
                     "A pause shorter than the grace can pass unseen. "
                     "The monitor itself can stop during a reboot.")
        else:
            self.say("No settings or lease questions. Grace unknown. Ready can outlast a reboot.")

    def snapshots(self, kind):
        batches = [r for r in select(self.kube, kind) if "items" in r]
        samples = []
        for batch in batches:
            keyed = {}
            for item in batch["items"]:
                meta = item["metadata"]
                key = self.key(kind, item)
                if kind == "leases" and meta.get("namespace") != "kube-node-lease":
                    continue
                if key in keyed:
                    self.defects.append("duplicate " + kind + " key " + key)
                keyed[key] = item
                samples.append((batch["t_ns"], key, item))
            self.copies[kind].append((batch["when"], keyed))
        if kind in self.watches:
            self.watch(kind, samples)
        history = defaultdict(list)
        for _, key, item in sorted(samples, key=lambda s: s[0]):
            history[key].append(item)
        return history

    def watch(self, kind, samples):
        rows = self.watches[kind]
        messages = [r for r in rows if "said" in r]
        endings = [r for r in rows if "ended" in r]
        initial = set()
        for r in messages:
            event = r["said"]
            if event["type"] == "BOOKMARK":
                continue
            if event["type"] not in ("ADDED", "MODIFIED"):
                self.need(False, kind + " watch " + event["type"])
                if event["type"] != "DELETED":
                    continue
            item = event["object"]
            samples.append((r["t_ns"], self.key(kind, item), item))
            if self.asked is None or r["t_ns"] < self.asked:
                initial.add(item["metadata"]["uid"])
        expected = {i["metadata"]["uid"] for phase, items in self.copies[kind]
                    if phase == "before" for i in items.values()}
        last = max((r["t_ns"] for r in self.kube), default=0)
        stop = (len(endings) == 1 and endings[0] is rows[-1] and endings[0]["ended"] == -15
                and not endings[0]["why"] and endings[0]["t_ns"] >= last)
        errors = sum(r["said"]["type"] == "ERROR" for r in messages)
        ok = stop and bool(expected) and expected <= initial and not errors
        self.need(ok, kind + " watch broken or incomplete")
        if errors:
            state = f"{errors} stream errors"
        elif stop:
            state = "no break seen through final query, likely recorder stop"
        elif endings:
            state = "ended, " + ("reset by peer" if "reset by peer" in endings[0]["why"]
                                else "early or abnormal stop")
        else:
            state = "end unknown"
        codes = ", ".join(f"{r['ended']} at {self.offset(r['t_ns'])}" for r in endings)
        after = (sum(r["t_ns"] > self.asked for r in messages)
                 if self.asked is not None else "n/a")
        self.say(f"{kind} watch {len(messages)} messages ({after} after order), "
                 f"{state} {codes}. Silence alone cannot prove it stayed open.")

    @staticmethod
    def key(kind, item):
        meta = item["metadata"]
        return ((meta.get("namespace", "default") + "/") if kind == "pods" else "") + meta["name"]

    def covered(self, kind, key):
        copies = self.copies[kind]
        return (all(key in items for _, items in copies)
                and {"before", "later"} <= {phase for phase, _ in copies})

    def event_counts(self, kind, name, reason, namespace=None):
        counts = []
        for r in select(self.kube, "events"):
            if "items" in r:
                counts.append(sum(e.get("count") or 1 for e in r["items"]
                                  if e.get("reason") == reason
                                  and e["involvedObject"].get("kind") == kind
                                  and e["involvedObject"].get("name") == name
                                  and (namespace is None or
                                       e["involvedObject"].get("namespace") == namespace)))
        return counts or [0]

    def nodes(self):
        nodes = self.snapshots("nodes")
        self.need(len(nodes) == 2, "need two nodes")
        changed = 0
        for name, series in sorted(nodes.items()):
            boots = [n["status"]["nodeInfo"].get("bootID") for n in series]
            uids = [n["metadata"].get("uid") for n in series]
            conditions = [next((c for c in n["status"]["conditions"] if c["type"] == "Ready"), {})
                          for n in series]
            ready = [c.get("status") for c in conditions]
            transitions = [c.get("lastTransitionTime") for c in conditions]
            bad = self.event_counts("Node", name, "NodeNotReady")
            reboot = self.event_counts("Node", name, "Rebooted")
            seen = self.covered("nodes", name) and all(boots)
            same = seen and steady(boots)
            changed += int(bool(seen and boots[0] != boots[-1]))
            status = "same boot" if same else "boot changed" if seen else "boot comparison unknown"
            negative = max(bad) > 0 or any(v in ("False", "Unknown") for v in ready)
            not_ready = "yes" if negative else "none seen"
            self.say(f"Node {name} {status}, status.nodeInfo.bootID {chain(boots)}. "
                     f"Ready {chain(ready)} x{len(ready)}, not ready {not_ready}, "
                     f"NodeNotReady events {chain(bad)}, Rebooted {chain(reboot)}.")
            self.need(same and steady(uids) and all(uids), name + " node or boot changed or missing")
            self.need(not negative and all(v == "True" for v in ready) and steady(transitions)
                      and max(reboot) == reboot[0], name + " readiness or reboot evidence")
            self.say(f"  Node UID {ids(uids)}, Ready lastTransitionTime {chain(transitions)}.")
        fresh = self.asked is not None and any(
            r["sent_ns"] > self.asked and r.get("items") for r in select(self.kube, "nodes"))
        self.restarted = (len(nodes) == changed == 2 and fresh
                          and "kube phase conflicts with order" not in self.defects)
        if self.restarted:
            self.say("Kubernetes returned with two new boots. Ready samples cannot rule that out. "
                     "The recording cannot exclude human help.")

    def leases(self):
        leases = self.snapshots("leases")
        if self.legacy:
            return
        names = {name for _, snapshot in self.copies["nodes"] for name in snapshot}
        for name in sorted(names | leases.keys()):
            specs = [r["spec"] for r in leases[name]]
            holders = [s.get("holderIdentity") for s in specs]
            stamps = [s["renewTime"] for s in specs]
            times = [datetime.fromisoformat(t) for t in stamps]
            covered = self.covered("leases", name) and name in names
            same = covered and steady(holders) and all(holders)
            back = any(b < a for a, b in pairwise(times))
            progress = covered and times[-1] > times[0]
            self.need(same and not back and progress, name + " lease failed or incomplete")
            result = ("advanced" if progress else "no net advance") if covered else "incomplete"
            if progress and self.asked is not None:
                result += " in post-order sample"
            self.say(f"Lease {name} holder {chain(holders)} (same={same}), renewTime "
                     f"{' -> '.join(stamps) or '?'}, {result}, step back={back}.")
        if leases:
            self.say("Renewals are sampled. The same holder name can survive a reboot. "
                     "Guest times do not locate a renewal on the observer clock.")

    def pods(self):
        history = self.snapshots("pods")
        self.need(history, "no pod baseline")
        for key, series in sorted(history.items()):
            uids = [p["metadata"].get("uid") for p in series]
            placed = [p["spec"].get("nodeName") for p in series]
            same = self.covered("pods", key) and steady(uids) and all(uids)
            present = [phase for phase, items in self.copies["pods"] if key in items]
            if same:
                label = "same pod"
            elif all(uids) and (not steady(uids) or ("before" not in present and "later" in present)):
                label = "new pod"
            else:
                label = "seen in " + (",".join(present) or "watch only")
            namespace, name = key.split("/", 1)
            starts = self.event_counts("Pod", name, "Started", namespace)
            running = [p["status"].get("phase") for p in series]
            self.say(f"{key} on {chain(placed)}, {label}, UID {ids(uids)}, "
                     f"{chain(running)}, Started events {chain(starts)}.")
            self.need(same and steady(placed) and all(placed) and max(starts) == starts[0]
                      and all(x == "Running" for x in running), key + " changed or missing")
            self.containers(key, series, same)

    def containers(self, key, series, same_pod):
        groups = (("containers", "containerStatuses"), ("initContainers", "initContainerStatuses"),
                  ("ephemeralContainers", "ephemeralContainerStatuses"))
        for spec, field in groups:
            states = [{s["name"]: s for s in p["status"].get(field, [])} for p in series]
            declared = [{c["name"] for c in p["spec"].get(spec, [])} for p in series]
            names = set().union(*states, *declared)
            if spec == "containers":
                self.need(names, key + " missing containers")
            for name in sorted(names):
                samples = [s.get(name, {}) for s in states]
                cids = [s.get("containerID") for s in samples]
                counts = [s.get("restartCount") for s in samples]
                started = [s.get("state", {}).get("running", {}).get("startedAt") for s in samples]
                valid = all(type(n) is int and n >= 0 for n in counts)
                complete = all(cids) and all(name in d for d in declared)
                same = same_pod and complete and steady(cids)
                delta = "unknown"
                if valid and same_pod:
                    delta = ("reset" if any(b < a for a, b in pairwise(counts))
                             else f"+{counts[-1]-counts[0]}")
                state = ("same" if same else "new" if complete and not steady(cids)
                         else "comparison incomplete")
                history = f"{counts[0]} -> {counts[-1]}" if steady(counts) else chain(counts)
                self.say(f"  {name} {state} containerID {ids(cids)}, restartCount {history} "
                         f"({delta}), started {chain(started)}.")
                ok = same and valid and steady(counts)
                if spec == "containers":
                    ok = ok and steady(started) and all(s.get("ready") is True for s in samples)
                self.need(ok, f"{key}/{name} container continuity failed")
        for c in series[0]["spec"].get("containers", []):
            args = c.get("args", [])
            if "redis-server" in args:
                pairs = list(pairwise(args))
                self.mem_only = ("--save", "") in pairs and ("--appendonly", "no") in pairs
            if c.get("image", "").split("/")[-1].startswith("postgres:"):
                mounts = {m["name"]: m["mountPath"] for m in c.get("volumeMounts", [])
                          if "postgres" in m["mountPath"]}
                hosts = [v["hostPath"]["path"] + " to " + mounts[v["name"]]
                         for v in series[0]["spec"].get("volumes", [])
                         if v["name"] in mounts and "hostPath" in v]
                self.say("  Postgres hostPath " + (", ".join(hosts) or "not shown at a data mount")
                         + ". A mount alone cannot prove a commit survived.")

    def socket(self, name):
        rows = self.client(name)
        sockets = select(rows, "connection")
        found = []
        for r in sockets:
            if len(r["found"]) == 1:
                s = r["found"][0]
                found.append(tuple(s.get(k) for k in ("socket", "port", "to_port", "state")))
            else:
                found.append(None)
        ok = (self.spans(sockets) and [r["when"] for r in sockets] == ["before", "after"]
              and steady(found) and all(type(n) is int and n > 0 for n in found[0])
              and found[0][-1] == 1)
        evidence = [f"{s[0]} {s[1]}->{s[2]} state {s[3]}" if s else f"{len(r['found'])} found"
                    for s, r in zip(found, sockets)]
        self.say(f"{name} socket " + " / ".join(evidence) + f", same established={ok}.")
        self.need(ok, name + " socket changed or missing")
        self.need(not any("ended" in r for r in rows), name + " ended")
        self.timing(name, rows, STREAMS[name])
        return ok

    def fresh(self, name):
        rows = self.client("another " + name)
        if self.asked is not None:
            rows = [r for r in rows if r["sent_ns"] > self.asked]
        elif name == "redis-cli" and len(select(rows, "server")) > 1:
            rows = rows[rows.index(select(rows, "server")[-1]):]
        replies = [r for r in rows if "said" in r]
        failures = [str(r["ended"]) for r in rows if "ended" in r]
        first = ("first reply " + self.offset(replies[0]["t_ns"]) if replies
                 else "no successful reply")
        if replies:
            delay = replies[0]["t_ns"] - replies[0]["sent_ns"]
            first += f" ({delay/MS:.3f} ms for that request)"
        self.say(f"New {name} connections, {first}, {len(replies)} answers"
                 + (", errors " + ", ".join(failures) if failures else "") + ".")
        self.need(replies and not failures, name + " new connection failed or missing")
        return rows

    def postgres(self):
        socket = self.socket("psql")
        rows = self.client("psql")
        fresh = self.fresh("psql")
        who = [r for r in select(rows, "who") if "said" in r]
        identity = []
        for r in who:
            fields = [[s.strip() for s in line.split("|")] for line in r["said"]]
            values = [f for f in fields if len(f) == 4 and f[0].isdigit() and f[1].isdigit()]
            if len(values) == 1 and values[0][2]:
                identity.append(values[0])
        pid = [x[0] for x in identity]
        tx = [x[1] for x in identity]
        start = [x[2] for x in identity]
        held = (socket and len(identity) == len(who) and self.spans(who)
                and steady(pid) and steady(start) and not any("ended" in r for r in rows))
        self.say(f"psql {len(who)} replies, PID {chain(pid)}, postmaster start {chain(start)}, "
                 f"transaction {chain(tx)}. Same session through checks={held}.")
        self.need(held, "psql session not proved")
        writes = select(rows, "write")
        acknowledged = inserts(rows, "write")
        hidden = answers(fresh, "hidden")
        open_row = inserts(rows, "row")
        inside = row_list(rows, "rows")
        commit = answers(rows, "commit")
        later = inserts(rows, "later")
        bench_rows = self.client("pgbench")
        bench_result = re.search(r"processed:\s*(\d+)/(\d+)", str(answers(bench_rows, "write")))
        bench = int(bench_result[1]) if bench_result else None
        begin = select(rows, "begin")
        before = begin and all(r["t_ns"] <= begin[0]["sent_ns"] for r in writes + bench_rows)
        self.need(before and acknowledged and len(acknowledged) == len(writes)
                  and bench and bench == int(bench_result[2]), "pre-BEGIN writes incomplete")
        when = self.offset(writes[-1]["t_ns"]) if writes else "unknown"
        self.say(f"Recent pre-BEGIN inserts acknowledged {numbers(acknowledged)} "
                 f"(last {when}), pgbench {bench_result[1]+'/'+bench_result[2] if bench_result else '?'}. "
                 "Implicit commits assumed.")
        ordered = [begin, select(rows, "row"), who, select(rows, "rows"),
                   select(fresh, "hidden"), select(rows, "commit")]
        sequence = all(a and b and a[-1]["t_ns"] <= b[0]["sent_ns"] for a, b in pairwise(ordered))
        across = (self.asked is None or (sequence and ordered[1][0]["t_ns"] < self.asked
                                        and ordered[3][0]["sent_ns"] > self.asked))
        lived = (held and steady(tx) and answers(rows, "begin") == ["BEGIN"]
                 and len(open_row) == 1 and inside == sorted(acknowledged + open_row)
                 and hidden == ["0"] and across and sequence)
        self.say(f"Open row {numbers(open_row)}, inside {numbers(inside)}, "
                 f"new reader count before commit {chain(hidden)}. "
                 f"Transaction survived={lived}, commit reply {chain(commit) if commit else 'none'}.")
        self.need(lived and commit == ["COMMIT"], "transaction or COMMIT not proved")
        if later or answers(rows, "later"):
            self.say(f"Later insert {numbers(later)}, replies {chain(answers(rows, 'later'))}.")
        self.need(len(later) == 1 and answers(rows, "later") == ["BEGIN", "INSERT 0 1", "COMMIT"],
                  "later transaction incomplete")
        for what in ("writes", "bench"):
            table = [reply(r) for r in select(fresh, "table")
                     if re.search(r"\." + what + "'", r["asked"])]
            actual = row_list(fresh, what)
            exact = (actual == sorted(acknowledged + open_row + later) if what == "writes"
                     else actual is not None and len(actual) == bench
                     and all(value == i for i, value in enumerate(actual, 1)))
            result = "absent" if table == ["f"] else "present" if table == ["t"] else "unknown"
            if actual is not None and table == ["f"]:
                result = "conflict: absent table but rows returned"
            detail = "no rows accessible" if table == ["f"] and actual is None else "rows " + numbers(actual)
            self.say(f"New psql {what} table {result}, {detail}.")
            self.need(table == ["t"] and exact,
                      "missing or unexpected committed " + what + " rows")

    def old_row(self):
        if not (self.path / "old.json").exists():
            self.say("Minute-old commit unknown (no old.json).")
            self.need(self.legacy, "missing old.json for a round with leases or settings")
            return
        row = self.document("old.json")
        if not (valid_time(row.get("sent_ns")) and valid_time(row.get("t_ns"))
                and row["t_ns"] >= row["sent_ns"]
                and (self.asked is None or row["sent_ns"] > self.asked)):
            self.defects.append("old.json invalid observation time")
        if "ended" in row:
            self.say(f"Minute-old commit unknown, probe ended {row['ended']}.")
            self.need(False, "old row query failed")
            return
        table, n = row.get("table"), row.get("rows")
        ok = table == "t" and n == "1"
        state = ("present" if ok else "absent" if (table == "f" and n in (None, "0"))
                 or (table == "t" and n == "0") else "unknown or conflicting")
        self.say(f"Minute-old commit {state}, table={table}, rows={n}, "
                 f"query {row.get('sent_ns')} to {row.get('t_ns')} ns.")
        self.need(ok, "minute-old row not proved")

    def redis(self):
        socket = self.socket("redis-cli")
        rows = self.client("redis-cli")
        fresh = self.fresh("redis-cli")
        runs = [next((s.split(":", 1)[1] for s in r.get("said", []) if s.startswith("run_id:")), None)
                for r in select(self.client("another redis-cli"), "server")]
        client_ids = answers(rows, "id")
        names = answers(rows, "name")
        same = (socket and steady(runs) and steady(client_ids) and steady(names)
                and self.spans(select(rows, "id")) and self.spans(select(rows, "name"))
                and self.spans(select(self.client("another redis-cli"), "server")))
        self.say(f"Redis run_id {ids(runs)}, CLIENT ID {chain(client_ids)}, "
                 f"name {chain(names)}, same connection and run={same}.")
        self.need(same, "Redis identity changed or missing")
        counts = select(rows, "count")
        replies = [r for r in counts if "said" in r]
        values = [number(reply(r)) for r in replies]
        increases = (bool(values) and values == list(range(1, len(values)+1))
                     and all(r["asked"].startswith("INCR ") for r in counts)
                     and steady([r["asked"] for r in counts]))
        got = answers(fresh, "count")
        expected_get = counts[0]["asked"].replace("INCR ", "GET ", 1) if counts else None
        keys_match = [r["asked"] for r in select(fresh, "count")] == [expected_get]
        kept = bool(values) and got == [str(values[-1])] and values[-1] is not None and keys_match
        continued = same and increases and self.spans(replies) and kept and len(replies) == len(counts)
        sample = f"{values[0]}..{values[-1]}" if increases else numbers(values)
        final = "empty" if got == [""] else chain(got)
        memory = "save off, appendonly no" if self.mem_only else "persistence unknown"
        self.say(f"Redis ({memory}) INCR {sample}, {len(values)}/{len(counts)} replies, "
                 f"new GET {final}, same key={keys_match}, continued={continued}.")
        self.need(continued, "counter continuity failed")
        sets = select(rows, "write")
        expected = [r["asked"].split()[-1] for r in sets if reply(r) == "OK"]
        read = select(fresh, "writes")
        actual = read[0].get("said", []) if read else []
        bench = re.search(r"(\d+) requests completed", str(answers(self.client("redis-benchmark"), "write")))
        saved = answers(fresh, "bench")
        nonempty = sum(bool(s) for s in actual)
        self.say(f"New Redis MGET {nonempty}/{len(sets)} nonempty, "
                 f"values match={actual == expected and bool(expected)}, "
                 f"benchmark GET {chain(saved) if saved != [''] else 'empty'} "
                 f"after {bench[1] if bench else '?'} increments.")
        self.need(expected and actual == expected and len(expected) == len(sets)
                  and bench and saved == [bench[1]], "Redis writes missing or different")

    def curl(self):
        socket = self.socket("curl")
        rows = self.client("curl")
        pings = select(rows, "ping")
        client_ids = answers(rows, "id")
        same = socket and steady(client_ids) and self.spans(select(rows, "id"))
        replies = []
        for i, r in enumerate(pings, 1):
            payload = str(i)
            if r["asked"] == "PING " + payload and r.get("said") == ["$" + str(len(payload)), payload]:
                replies.append(r)
        transfers = select(rows, "download")
        ok = same and self.spans(replies) and len(replies) == len(pings)
        if pings:
            self.say(f"curl is a Redis client here. CLIENT ID {chain(client_ids)}, "
                     f"{len(replies)}/{len(pings)} numbered PING echoes match bytes and value, "
                     f"continued={ok}.")
            self.need(ok, "curl Redis session or PING payload failed")
        if not transfers:
            self.say("Download unknown. No transfer result, file length or checksum.")
            self.need(pings, "no curl work recorded")
        for r in transfers:
            # Explicit transfer evidence only. A PING length is never a file size.
            want, got = r["asked"], r.get("said")
            if not isinstance(want, dict) or not isinstance(got, dict):
                self.need(False, "unrecognized or failed download")
                self.say("Download result unavailable or unrecognized.")
                continue
            fields = [k for k in ("bytes", "sha256") if k in want]
            crosses = self.asked is None or r["sent_ns"] < self.asked < r["t_ns"]
            ok = (socket and crosses and got.get("complete") is True and bool(fields)
                  and all(want[k] is not None and got.get(k) == want[k] for k in fields))
            proof = ", ".join(f"{k} {got.get(k)} of {want[k]}" for k in fields)
            self.say(f"Download {proof}, complete and matched={ok}.")
            self.need(ok, "download incomplete or mismatched")

    def report(self):
        # Preserve independent evidence even when a nested field is malformed.
        for inspect in (self.transcript, self.logs, self.api, self.nodes, self.leases, self.pods,
                        self.postgres, self.old_row, self.redis, self.curl):
            try:
                inspect()
            except (KeyError, TypeError, IndexError, AttributeError, ValueError, OverflowError) as exc:
                self.defects.append(f"{inspect.__name__} invalid record ({type(exc).__name__})")
        if self.defects:
            self.say("Input problems | " + " | ".join(self.defects))
        if self.calm:
            verdict = "CALM"
        elif self.asked is None:
            verdict = "NOT KNOWN"
        elif self.lost:
            verdict = "LOST"
        elif self.restarted:
            verdict = "STARTED AGAIN"
        elif self.defects or self.reasons:
            verdict = "NOT KNOWN"
        else:
            verdict = "WENT ON"
        if self.reasons and verdict == "NOT KNOWN":
            self.say("Continuity unproved | " + " | ".join(self.reasons))
        return "\n".join([*self.out, verdict])


def count(path):
    return Round(path).report()


def main():
    parser = argparse.ArgumentParser(description="Compare K3s snapshots and recorded replies.")
    parser.add_argument("folders", nargs="+", type=Path)
    args = parser.parse_args()
    print("\n\n".join(count(path) for path in args.folders))


if __name__ == "__main__":
    main()
