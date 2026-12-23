"""Decide from the caller's files. Missing evidence cannot erase a violation."""
import json
import re
from pathlib import Path
from typing import Literal

if __package__:
    from .witness import (BOOT, DIGEST, IDENTITY, RECOVERY, Missing, fresh_pulse, progress, replay,
                          unique_fields, validate)
    from .work import sha
    from .faults import catalog, schedule
else:
    from witness import (BOOT, DIGEST, IDENTITY, RECOVERY, Missing, fresh_pulse, progress, replay,
                         unique_fields, validate)
    from work import sha
    from faults import catalog, schedule

Verdict = Literal["PASS", "FAIL", "INCOMPLETE", "INVALID"]
OUTCOMES = ("PASS", "FAIL", "INCOMPLETE", "INVALID")
FAULT = re.compile(r"segfault at .*? error (?:44|46)\b|exitcode=0x0000008b\b")


def totals(verdicts):
    counts = dict.fromkeys(OUTCOMES, 0)
    for verdict in verdicts:
        counts[verdict] += 1
    return counts


def platform_faults(console):
    return [m[0] for m in FAULT.finditer(console)]


def read(path):
    rows = []
    try:
        if path.is_symlink() or not path.is_file():
            return [], False
        with path.open("rb") as f:
            for line in f:
                if not line.endswith(b"\n"):
                    return rows, False
                obj = json.loads(line, object_pairs_hook=unique_fields)
                if not isinstance(obj, dict):
                    return rows, False
                rows.append(obj)
    except (OSError, ValueError, RecursionError):
        return rows, False
    return rows, bool(rows)


SCHEMA = 3  # of a round's files. A round in an older form counts for nothing.
VERSION = "vx 0.1.18, built from 0f4ed9dccf6d9d2bd8edb43688d1fee419f07a7d."


def server_record(meta):
    return (meta.get("schema") == SCHEMA and meta.get("virtax") == VERSION
            and meta.get("post_notifiers") is False
            and all(type(meta.get(k)) is int and meta[k] > 0
                    for k in ("server", "start_ns", "start_ticks", "end_ticks", "qemu_pid"))
            and meta["server"] <= 99
            and re.fullmatch(r"[0-9a-f]{32}", meta.get("event_id", ""))
            and all(isinstance(meta.get(k), str) and BOOT.fullmatch(meta[k])
                    for k in ("server_boot_before", "server_boot_after")))


def check_trial(meta, boundary, messages):
    required = {"start_ticks", "end_ticks", "qemu_pid", "trial", "server_boot_before",
                "server_boot_after", "event_id", "server", "start_ns", "post_notifiers"}
    if not (required & meta.keys() or "event_id" in boundary):
        return "PASS"  # Standalone controls have no server trial.
    if not server_record(meta) or not isinstance(meta.get("trial"), dict):
        return "INCOMPLETE"
    if (not all(m.get("expected_proof") for m in messages) or not meta["event_id"]
            or boundary.get("event_id") != meta["event_id"]):
        return "INCOMPLETE"
    if (meta["start_ticks"] != meta["end_ticks"] or
            meta["server_boot_before"] != meta["server_boot_after"]):
        return "FAIL"
    cases, seeds = catalog()
    trial = meta["trial"]
    if (trial not in schedule(cases, seeds, len(seeds)) or trial["case"] != meta["case"]
            or trial["first"] != meta["first"] or trial["seed"] != boundary.get("seed")):
        return "INCOMPLETE"
    return "PASS"


def silent(steps, stamps, messages, answers):
    """The server is proven back and the last question got the whole recovery time, for nothing."""
    boots = [steps.get("kernel_changed", {}).get(k) for k in ("before", "after")]
    stream = steps.get("stream", {})
    if (not all(isinstance(b, str) and BOOT.fullmatch(b) for b in boots) or boots[0] == boots[1]
            or stream.get("result") != "missing_reply" or len(messages) != len(answers) + 1):
        return False
    waited = min(stream["waited_ms"], stamps["stream"] - messages[-1]["t_ms"])
    return waited >= RECOVERY * 1000 and stamps["kernel_changed"] <= stamps["stream"]


def judge(path: Path) -> Verdict:
    try:
        for log in Path(path).glob("console-*.log"):
            if log.is_symlink() or not log.is_file():
                return "INCOMPLETE"
            if platform_faults(log.read_text(errors="replace")):
                return "INVALID"
        return evaluate(path)
    except (KeyError, TypeError, ValueError, OverflowError, IndexError, OSError):
        return "INCOMPLETE"


def evaluate(path):
    path = Path(path)
    inputs = [read(path / name) for name in ("events.jsonl", "caller.jsonl", "guest.jsonl",
                                            "meta.json", "verdict.json")]
    events, messages, answers, metas, results = [rows for rows, ok in inputs]
    missing = not all(ok for rows, ok in inputs) or len(metas) != 1 or len(results) != 1
    if metas and "provenance" in metas[0]:
        scan = path / "console-scan.log"
        if not scan.is_file() or not scan.read_bytes().startswith(b"checked "):
            return "INCOMPLETE"
    steps, stamps = {}, {}
    confirmed = set()
    last = -1
    for i, event in enumerate(events, 1):
        step, data = event.get("step"), event.get("data")
        if not isinstance(data, dict) or not isinstance(step, str):
            missing = True
            continue
        if step == "confirmed":
            txid = data.get("txid")
            if not isinstance(txid, str) or not txid:
                missing = True
            elif txid in confirmed:
                return "FAIL"
            else:
                confirmed.add(txid)
            continue
        if step == "read_back":
            ids = data.get("txids")
            if not isinstance(ids, list) or not all(type(t) is str for t in ids):
                missing = True
            elif not confirmed.issubset(ids) or len(set(ids)) != len(ids):
                return "FAIL"
            continue
        if step in steps or step in {"guest_error", "reconnect"}:
            return "FAIL"
        if step == "stream" and data.get("result") not in (
                None, "continuous", "missing_reply", "missing_boundary", "missing_transcript",
                "unproven_pulse", "missing_processor", "missing_console", "missing_devices", "missing_timer"):
            return "FAIL"
        if not {"count", "server", "step", "line", "file", "kind", "text"} <= event.keys():
            missing = True
        if type(event.get("t_ms")) is not int or event.get("line") != i:
            missing = True
        elif event["t_ms"] < last:
            return "FAIL"
        else:
            last = event["t_ms"]
        steps[step], stamps[step] = data, event.get("t_ms")
    initial = steps.get("open", {})
    first = initial.get("first")
    session = initial.get("session")
    missing |= first not in ("caller", "guest") or not IDENTITY <= initial.keys()
    for row in answers + [steps.get("inspection", {})]:
        if any(row[k] != initial[k] for k in IDENTITY & row.keys() & initial.keys()):
            return "FAIL"
    for rows in (messages, answers):
        last = 0
        for row in rows:
            n = row.get("count")
            if type(n) is not int:
                missing = True
                continue
            if n <= last:
                return "FAIL"
            if n != last + 1:
                missing = True
            last = n
    previous = sent = -1
    probes = []
    for row in answers:
        if row.get("proof_ok") is False or row.get("proof") == "0" * 64:
            return "FAIL"
        if not IDENTITY | {"clock", "count", "op", "chain", "proof", "proof_ok", "t_ms"} <= row.keys():
            missing = True
            continue
        try:
            validate({k: v for k, v in row.items() if k not in ("t_ms", "proof_ok", "reverse", "devices")},
                     {"clock", "count", "op", "chain"})
        except ValueError:
            return "FAIL"
        missing |= row["proof_ok"] is not True
        if "reverse" not in row:
            missing = True
        elif row["reverse"] != row["chain"]:
            return "FAIL"
        if row["count"] == 1 or row["op"] == "challenge":
            try:
                progress(row.get("devices"), row["chain"], probes[0] if probes else None, cpus=2)
                probes.append(row["devices"])
            except Missing:
                missing = True
            except ValueError:
                return "FAIL"
        if row["clock"] <= previous:
            return "FAIL"
        previous = row["clock"]
    if not isinstance(session, str) or not DIGEST.fullmatch(session):
        missing = True
    for i, (msg, ans) in enumerate(zip(messages, answers), 1):
        try:
            if msg["count"] != i or ans["count"] != i:
                missing = True
                continue
            if (msg["op"] != ans["op"] or replay(messages[:i]) != ans["chain"]
                    or msg["sender"] != ("guest" if msg["op"] == "pulse" else "caller")
                    or not sent <= msg["t_ms"] <= ans["t_ms"]
                    or (session and msg["session"] != session)):
                return "FAIL"
            if msg["op"] == "pulse" and msg["nonce"] != sha(bytes.fromhex(messages[i-2]["nonce"])):
                return "FAIL"
            if "expected_proof" not in msg:
                missing = True
            elif msg["expected_proof"] != ans["proof"]:
                return "FAIL"
            sent = ans["t_ms"]
        except (KeyError, TypeError, ValueError, IndexError):
            missing = True
    if silent(steps, stamps, messages, answers):
        return "FAIL"
    if missing or not results or not metas:
        return "INCOMPLETE"
    result, meta = results[0], metas[0]
    case = meta.get("case")
    if case == "panic" or "panic" in steps or confirmed:
        # Kernel recovery and the database workload have separate acceptance gates.
        return "INCOMPLETE"
    if case != "live" or steps.get("boundary", {}).get("case") != case:
        return "INCOMPLETE"
    ops = ["work", "arm", "pulse"] if first == "guest" else ["work", "work"]
    ops += ["challenge", "finish"]
    if (meta.get("schema") != SCHEMA or initial.get("cpus") != 2 or initial.get("streams") != 2
            or len(probes) != 2 or result.get("console") != [p["console"] for p in probes]
            or len(answers) != len(ops) or len(messages) != len(ops)
            or "disk_survived" not in meta or len(events) != 4
            or result.get("verdict") != "PASS" or steps.get("close") != result
            or steps.get("stream") != {"count": len(ops), "result": "continuous"}
            or list(steps) != ["open", "boundary", "stream", "close"]
            or not isinstance(meta.get("before"), dict) or not isinstance(meta.get("after"), dict)
            or not all(meta["before"].get(k) for k in ("id", "on", "made", "phase"))
            or not meta.get("virtax") or meta.get("first") != first
            or not {"first_count", "last_count", "chain", "reason"} | IDENTITY <= result.keys()):
        return "INCOMPLETE"
    if meta["virtax"] != VERSION:
        return "INCOMPLETE"
    if (not events[0]["t_ms"] <= messages[0]["t_ms"]
            or not answers[1]["t_ms"] <= events[1]["t_ms"] <= messages[2]["t_ms"]
            or answers[-1]["t_ms"] > events[2]["t_ms"]
            or [e["count"] for e in events] != [None, 2, len(ops), len(ops)]
            or any(e["server"] != 0 or e["file"] != "events.jsonl" or e["kind"] != "witness"
                   or e["text"] != e["step"] for e in events)
            or result["chain"] != answers[-1]["chain"] or result["last_count"] != len(ops)
            or result["first_count"] != 3 or result["reason"] != "continuous"
            or any(result[k] != initial[k] for k in IDENTITY)
            or [m["op"] for m in messages] != ops or len({m["nonce"] for m in messages}) != len(ops)
            or meta["before"] != meta["after"] or meta["before"]["phase"] != "running"
            or meta.get("disk_survived") is not True or events[1]["count"] != 2):
        return "FAIL"
    if first == "guest" and not fresh_pulse(
            messages[1]["t_ms"], messages[2]["t_ms"], answers[1], answers[2]):
        return "INCOMPLETE"
    return check_trial(meta, steps["boundary"], messages)
