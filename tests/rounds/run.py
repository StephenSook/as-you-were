"""Run the plain controls against an explicitly selected, isolated QEMU server."""
import argparse
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import subprocess
import time

if __package__:
    from .faults import BARRIERS, boot, catalog, schedule
    from .judge import judge
    from .virtax import Rig, SERVER, session, startup
    from .witness import replay, save
else:
    from faults import BARRIERS, boot, catalog, schedule
    from judge import judge
    from virtax import Rig, SERVER, session, startup
    from witness import replay, save


def target(rig):
    net = os.environ.get("AYW_NET", "")
    state = Path(os.environ.get("AYW_STATE", ""))
    if (not state.is_absolute() or state.resolve() != state or not net.isdecimal()
            or not 1 <= int(net) <= 255 or not 1 <= int(rig.number) <= 99):
        raise ValueError("AYW_STATE, AYW_NET or server")
    if os.path.samefile("/proc/self/ns/net", "/proc/1/ns/net"):
        raise ValueError("run inside the dedicated network namespace")
    name = f"ayw{net}-{rig.number}"
    folder = state / name
    if folder.resolve() != folder or not (Path("/sys/class/net") / name).exists():
        raise ValueError("server tap or state")
    for p in (state, folder):
        st = p.stat()
        if st.st_uid != os.geteuid() or st.st_mode & 0o077:
            raise ValueError("private server state")
    info = dict(line.split("=", 1) for line in rig.call("show", timeout=5).splitlines())
    pid = int(info["pid"])
    proc = Path("/proc") / str(pid)
    args = (proc / "cmdline").read_bytes().decode().split("\0")
    if (info["folder"] != str(folder) or info["bridge"] != "ayw" + net or
            (proc / "exe").resolve().name != "qemu-system-x86_64" or
            args[args.index("-name") + 1] != name or
            args[args.index("-pidfile") + 1] != str(folder / "qemu.pid")):
        raise ValueError("wrong QEMU process")
    return folder, pid, int((proc / "stat").read_text().rsplit(")", 1)[1].split()[19])


@contextmanager
def locked_server(rig):
    bound = target(rig)
    with (bound[0] / "lock").open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if target(rig) != bound:
            raise ValueError("server changed")
        yield bound


def run_trial(rig, bound, trial, out):
    case = trial["case"]
    prior = boot(rig)
    before = rig.state()
    ident = secrets.token_hex(16)
    if target(rig) != bound:
        raise ValueError("server changed")
    w = rig.witness(out, trial["first"])
    try:
        # Keep the boundary in the caller's clock domain.
        delay = trial["delay_ms"] / 1000
        time.sleep(delay)
        w.mark("boundary", dict(case=case, event_id=ident, seed=trial["seed"]))
        diagnostic = None
        if case == "restart":
            diagnostic = rig.restart()
        elif case == "panic":
            BARRIERS["random_panic"](rig, w, prior, ident)
            diagnostic = rig.inspection
        elif case != "live":
            raise ValueError("unsupported case")
        result = w.check(diagnostic=diagnostic, recovery=case == "panic")
        diagnostic = next((e["data"] for e in w.steps if e["step"] == "inspection"), None)
        now = target(rig)
        after = rig.state()
        save(out / "meta.json", dict(case=case, first=w.first, trial=trial, schema=2,
             event_id=ident, virtax=rig.version, before=before, after=after,
             server_boot_before=prior, server_boot_after=boot(rig),
             qemu_pid=bound[1], start_ticks=bound[2], end_ticks=now[2],
             disk_survived=(diagnostic or result).get("disk") == w.before["disk"]), "x")
        if now != bound:
            raise ValueError("server changed")
        verdict = judge(out)
        stream = next(e["data"]["result"] for e in w.steps if e["step"] == "stream")
        return verdict, result["reason"], stream
    finally:
        w.close()


def observed(path, trial):
    """Coverage is separate from a known failure of continuity."""
    meta = json.loads((path / "meta.json").read_text())
    rows = [json.loads(line) for line in (path / "events.jsonl").read_text().splitlines()]
    events = {row["step"]: row["data"] for row in rows}
    if (meta["trial"] != trial or meta["case"] != trial["case"] or
            meta["start_ticks"] != meta["end_ticks"] or not meta["disk_survived"]
            or meta["before"] != meta["after"]):
        return False
    initial = events["open"]
    if (events["boundary"]["event_id"] != meta["event_id"] or
            events["boundary"]["seed"] != trial["seed"] or
            events["boundary"]["case"] != trial["case"]):
        return False
    caller = [json.loads(s) for s in (path / "caller.jsonl").read_text().splitlines()]
    guest = [json.loads(s) for s in (path / "guest.jsonl").read_text().splitlines()]
    if len(guest) < 2 or len(caller) not in (len(guest), len(guest) + 1):
        return False
    for n, reply in enumerate(guest, 1):
        msg = caller[n - 1]
        if (reply["count"] != n or reply["op"] != msg["op"] or
                msg["session"] != initial["session"] or replay(caller[:n]) != reply["chain"]
                or msg["expected_proof"] != reply["proof"] or reply["proof_ok"] is not True):
            return False
    if trial["case"] in ("restart", "panic"):
        new = events["inspection"]
        if (any(new[k] == initial[k] for k in ("boot", "ram_hash", "shell_hash"))
                or initial["disk"] != new["disk"] or events["close"]["reason"] != "guest_restarted"):
            return False
        # A quiet socket gives no reset evidence. Only count the independent
        # console and boot observations in that case, never infer a reset.
        stream = events["stream"]["result"]
        timed_out = (trial["case"] == "panic" and stream == "missing_reply"
                     and events.get("traffic_stopped", {}).get("reason") == "TimeoutError"
                     and len(caller) == len(guest) + 1)
        if stream != "original_connection_lost" and not timed_out:
            return False
    if trial["case"] != "panic":
        return meta["server_boot_before"] == meta["server_boot_after"] and "panic" not in events
    panic, changed = events["panic"], events["kernel_changed"]
    return (len(rows) == len(events) and
            all(events[name]["event_id"] == meta["event_id"]
                for name in ("boundary", "dispatch", "panic", "kernel_changed"))
            and panic["hits"] == 1 and panic["console_from"] >= events["dispatch"]["offset"]
            and panic["line"] + "\n" == (path / "console-1.txt").read_text()
            and "Kernel panic" in panic["line"]
            and changed["before"] == meta["server_boot_before"]
            and changed["after"] == meta["server_boot_after"]
            and changed["before"] != changed["after"])


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", required=True)
    p.add_argument("--rig", choices=["qemu", "metal"], required=True)
    p.add_argument("--suite", choices=["A", "B", "D", "all"], required=True)
    p.add_argument("--rounds", required=True, type=int)
    p.add_argument("--server", type=int, default=os.getenv("AYW_SERVER_NUMBER"))
    args = p.parse_args()
    cases, seeds = catalog()
    if not re.fullmatch("[a-z][a-z0-9-]{0,39}", args.run) or not 1 <= args.rounds <= len(seeds):
        p.error("run ID or rounds")
    if args.rig != "qemu" or args.suite != "A" or not args.server:
        print("INCOMPLETE: these controls require --rig qemu --suite A and an explicit server")
        return 2
    root = Path("results") / args.run
    root.mkdir(parents=True)
    trials = list(schedule(cases, seeds, args.rounds))
    save(root / "cases.json", trials, "x")
    rig = Rig(args.server, os.getenv("AYW_SERVER", SERVER))
    ok = True
    try:
        with locked_server(rig) as bound, session(args.run) as owner:
            with startup():
                rig.create(owner)
            for trial in trials:
                out = root / f"{trial['round']}-{trial['case']}"
                try:
                    verdict, reason, stream = run_trial(rig, bound, trial, out)
                    hit = observed(out, trial)
                except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as e:
                    verdict, reason, hit, stream = judge(out), type(e).__name__, False, None
                    if verdict == "PASS":
                        verdict = "INCOMPLETE"
                save(root / "rounds.jsonl", dict(**trial, verdict=verdict, observed=reason,
                     hits=int(hit), stream=stream))
                print(out.name, verdict, reason, "hits", int(hit), flush=True)
                ok &= hit and verdict == trial["expected"] and reason == trial["reason"]
                if not hit:
                    break
    except (Exception, KeyboardInterrupt) as e:
        save(root / "interrupted.json", dict(status="INCOMPLETE", reason=type(e).__name__), "x")
        print("INCOMPLETE", type(e).__name__, "check the session journal", flush=True)
        return 2
    print("Plain controls only. Recovery is INCOMPLETE.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
