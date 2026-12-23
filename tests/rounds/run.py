"""Run the plain controls against an explicitly selected, isolated QEMU server."""
import argparse
from datetime import datetime, timezone
from hashlib import sha256
from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import time

if __package__:
    from .faults import BARRIERS, boot, catalog, crash_matches, schedule
    from .judge import SCHEMA, judge, read, server_record, totals
    from .virtax import Rig, SERVER, recovery, session, startup
    from .witness import BOOT, IDENTITY, RECOVERY, SILENT, Missing, progress, replay, save, struck
else:
    from faults import BARRIERS, boot, catalog, crash_matches, schedule
    from judge import SCHEMA, judge, read, server_record, totals
    from virtax import Rig, SERVER, recovery, session, startup
    from witness import BOOT, IDENTITY, RECOVERY, SILENT, Missing, progress, replay, save, struck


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
    master = Path("/sys/class/net") / name / "master"
    if folder.resolve() != folder or master.resolve(strict=True).name != "ayw" + net:
        raise ValueError("server tap or state")
    for p in (state, folder):
        st = p.stat()
        if st.st_uid != os.geteuid() or stat.S_IMODE(st.st_mode) != 0o700:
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
    fd = os.open(bound[0] / "lock", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, "rb") as lock:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.geteuid():
            raise ValueError("server lock")
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if target(rig) != bound:
            raise ValueError("server changed")
        yield bound


def provenance(rig):
    values = rig.call("ssh", "uname -r; grep -m1 '^model name' /proc/cpuinfo; "
                      "sha256sum /root/cluster/SHA256SUMS", timeout=10).splitlines()
    kernel, cpu, release = values
    digest = release.split()[0]
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("release manifest")
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True, text=True, timeout=5)
    revision = commit.stdout.strip() if not commit.returncode else os.getenv("AYW_COMMIT")
    if not revision or not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("commit")
    source = {p.name: sha256(p.read_bytes()).hexdigest()
              for p in sorted(Path(__file__).parent.glob("*.py"))}
    return dict(commit=revision, source_sha256=source, release_sha256=digest,
                date_utc=datetime.now(timezone.utc).isoformat(), kernel=kernel,
                cpu=cpu.split(":", 1)[1].strip(), guest_image=rig.image)


def run_trial(rig, bound, trial, out):
    case = trial["case"]
    prior = boot(rig)
    build = provenance(rig)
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
            if target(rig) != bound:
                raise ValueError("server changed before dispatch")
            diagnostic = BARRIERS["random_panic"](rig, w, prior, ident) or rig.inspection
        elif case != "live":
            raise ValueError("unsupported case")
        result = w.check(diagnostic=diagnostic, recovery=case == "panic")
        diagnostic = next((e["data"] for e in w.steps if e["step"] == "inspection"), None)
        now = target(rig)
        after = rig.state(after=True)
        save(out / "meta.json", dict(case=case, first=w.first, trial=trial, schema=SCHEMA,
             event_id=ident, provenance=build, virtax=rig.version, before=before, after=after,
             server_boot_before=prior, server_boot_after=boot(rig), post_notifiers=False,
             server=int(rig.number), start_ns=w.start,
             qemu_pid=bound[1], start_ticks=bound[2], end_ticks=now[2],
             disk_survived=(diagnostic or result).get("disk") == w.before["disk"]), "x")
        if now != bound:
            raise ValueError("server changed")
        stream = next(e["data"]["result"] for e in w.steps if e["step"] == "stream")
        return result["reason"], stream
    finally:
        w.close()


def observed(path, trial):
    """Coverage is separate from a known failure of continuity."""
    try:
        return coverage(path, trial)
    except (KeyError, TypeError, IndexError, ValueError, OSError, Missing):
        return False


def coverage(path, trial):
    def load(name):
        rows, ok = read(path / name)
        if not ok:
            raise Missing(name)
        return rows

    meta, = load("meta.json")
    result, = load("verdict.json")
    rows = load("events.jsonl")
    events = {row["step"]: row["data"] for row in rows}
    silent = trial["case"] == "panic" and result["reason"] in SILENT
    if (len(events) != len(rows) or result != events["close"]
            or not silent and result["reason"] != trial["reason"] or result["verdict"] != trial["expected"]
            or trial not in schedule(*catalog(), trial["round"])
            or meta["first"] != trial["first"] or events["open"]["first"] != trial["first"]
            or not server_record(meta)):
        return False
    if (meta["trial"] != trial or meta["case"] != trial["case"] or
            meta["start_ticks"] != meta["end_ticks"] or meta["before"]["phase"] != "running"):
        return False
    # A guest that never answers again shows no disk, and virtax may call its machine stopped.
    if not silent and (not meta["disk_survived"] or meta["before"] != meta["after"]):
        return False
    initial = events["open"]
    if (events["boundary"]["event_id"] != meta["event_id"] or
            events["boundary"]["seed"] != trial["seed"] or
            events["boundary"]["case"] != trial["case"]):
        return False
    caller, guest = load("caller.jsonl"), load("guest.jsonl")
    if len(guest) < 2 or len(caller) not in (len(guest), len(guest) + 1):
        return False
    if (initial["cpus"] != 2 or initial["streams"] != 2 or caller[2]["sender"] != trial["first"]
            or not guest[1]["t_ms"] <= rows[1]["t_ms"] <= caller[2]["t_ms"]):
        return False
    progress(guest[0]["devices"], guest[0]["chain"], cpus=2)
    for n, reply in enumerate(guest, 1):
        msg = caller[n - 1]
        if (reply["reverse"] != reply["chain"] or any(reply[k] != initial[k] for k in IDENTITY)
                or reply["count"] != n or reply["op"] != msg["op"] or
                msg["session"] != initial["session"] or replay(caller[:n]) != reply["chain"]
                or msg["expected_proof"] != reply["proof"] or reply["proof_ok"] is not True):
            return False
    if not silent and trial["case"] in ("restart", "panic"):
        new = events["inspection"]
        # Probe the new boot too, but never credit it as old-machine progress.
        progress(new["devices"], new["challenge"], cpus=2)
        if new["printed"] is not True or not BOOT.fullmatch(new["boot"]):
            return False
        if (any(new[k] == initial[k] for k in ("boot", "ram_hash", "shell_hash"))
                or initial["disk"] != new["disk"] or events["close"]["reason"] != "guest_restarted"):
            return False
        # A quiet socket gives no reset evidence. Only count the independent
        # console and boot observations in that case, never infer a reset.
        stream = events["stream"]["result"]
        stopped = events.get("traffic_stopped", {})
        timed_out = (trial["case"] == "panic" and stream == "missing_reply"
                     and (stopped.get("reason") == "new_start" or stopped.get("reason") == "TimeoutError"
                          and stopped.get("silence_ms", RECOVERY * 1000) >= RECOVERY * 1000)
                     and len(caller) == len(guest) + 1)
        if stream != "original_connection_lost" and not timed_out:
            return False
    if judge(path) != trial["expected"]:
        return False
    if trial["case"] != "panic":
        return meta["server_boot_before"] == meta["server_boot_after"] and "panic" not in events
    panic, changed = events["panic"], events["kernel_changed"]
    stamps = {row["step"]: row["t_ms"] for row in rows}
    server = meta["server"]
    console = path / f"console-{server}.log"
    return (type(server) is int and 1 <= server <= 99 and not console.is_symlink()
            and console.is_file() and panic["console"] == console.name
            and panic["planted"] == "sysrq"
            and struck(caller, panic["offset_ms"], stamps["panic"])
            and stamps["dispatch"] <= panic["offset_ms"] <= stamps["panic"] <= stamps["kernel_changed"]
            and panic["offset_ms"] == (panic["asked_ns"] - meta["start_ns"]) // 1_000_000
            and all(events[k]["server"] == server for k in ("dispatch", "panic", "kernel_changed"))
            and all(events[name]["event_id"] == meta["event_id"]
                for name in ("boundary", "dispatch", "panic", "kernel_changed"))
            and panic["hits"] == 1 and panic["console_from"] >= events["dispatch"]["offset"]
            and crash_matches(console.read_text(), panic["line"])
            and changed["before"] == meta["server_boot_before"]
            and changed["after"] == meta["server_boot_after"]
            and changed["before"] != changed["after"])


def rounds(rig, bound, trials, root, answers=None):
    """Every trial that reached the guest counts. One that missed it ends the run."""
    ok, answers = True, [] if answers is None else answers
    for trial in trials:
        out = root / f"{trial['round']}-{trial['case']}"
        offset, stream, error = -1, None, None
        try:
            offset = int(rig.call("console", "--size", timeout=5))
            with recovery():
                reason, stream = run_trial(rig, bound, trial, out)
        except (Exception, KeyboardInterrupt) as e:
            error, reason = e, type(e).__name__
        scan = rig.scan(out, offset)
        verdict = judge(out)
        if scan == "INVALID" or verdict == "INVALID":
            verdict, reason = "INVALID", "server_fault"
        elif scan == "unchecked" or (error and verdict == "PASS"):
            verdict = "INCOMPLETE"
        answers.append(verdict)
        hit = not error and scan == "checked" and observed(out, trial)
        save(root / "rounds.jsonl", dict(**trial, verdict=verdict, observed=reason,
             hits=int(hit), stream=stream, console_scan=scan))
        if error:
            raise error
        print(out.name, verdict, reason, "hits", int(hit), flush=True)
        ok &= hit and verdict == trial["expected"] and reason == trial["reason"]
        if not hit:
            break
        if reason in SILENT:
            with recovery():
                rig.revive()
    return ok, answers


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
    answers = []
    try:
        with locked_server(rig) as bound, session(args.run) as owner:
            with startup():
                rig.create(owner)
            ok, _ = rounds(rig, bound, trials, root, answers)
    except (Exception, KeyboardInterrupt) as e:
        save(root / "interrupted.json", dict(status="INCOMPLETE", reason=type(e).__name__), "x")
        print("INCOMPLETE", type(e).__name__, "check the session journal", flush=True)
        return 2
    finally:
        save(root / "totals.json", totals(answers), "x")
    print("Plain controls only. Recovery is INCOMPLETE.")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
